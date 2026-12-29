import asyncio
import json
import random
import os
import sqlite3
import html

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from dotenv import load_dotenv

load_dotenv()
bot_token = os.getenv('BOT_TOKEN')

with open('phrases.json', 'r', encoding='utf-8') as f:
    phrases = json.load(f)

conn = sqlite3.connect('users.db')
cursor = conn.cursor()

cursor.execute("""
    CREATE TABLE IF NOT EXISTS scores (
        chat_id INTEGER,
        phrase_id INTEGER,
        score INTEGER,
        PRIMARY KEY (chat_id, phrase_id)
    )
""")
conn.commit()

bot = Bot(token=bot_token)
dp = Dispatcher()

# Словарь пользовательских ID с их текущими, а также предыдущими фразами.
asked = {}
prev_phrase = {}


#   Функция для добавления пользователя в БД, а также проверки его наличия там
async def init_user(chat_id: int):
    rows = [(chat_id, item['id'], 1) for item in phrases]
    cursor.executemany(
        'INSERT OR IGNORE INTO scores VALUES (?, ?, ?)', 
        rows
    )
    conn.commit()


async def send_about(first_name: str, reply_message: types.Message):
    user_name = html.escape(first_name)
    await reply_message.answer(      
        f'<b>Привет, {user_name}!</b>\n\n'
        'Этот бот поможет натренировать английские артикли (<b>a</b>, <b>the</b> и <b>нулевой артикль</b>).\n'
        'Как это работает:\n'
        '1. Тебе приходит фраза с пропуском.\n'
        '2. Ты выбираешь нужный артикль (или не подставляешь вовсе).\n'
        '3. За верный ответ ты <b>получаешь</b> балл, а за ошибку – <b>теряешь</b> '
        '<i>(и эта фраза будет попадаться чаще, чтобы ты её точно запомнил).</i>\n\n',
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text='Меню', callback_data='menu')
                ]
            ]
        )
    )


@dp.callback_query(F.data == 'about')
async def aboutbot(callback: types.CallbackQuery):
    await callback.answer()
    first_name = callback.from_user.first_name if callback.from_user else ''
    await send_about(first_name, callback.message)


@dp.message(Command('start'))
async def start(message: types.Message):
    chat_id = message.chat.id
    await init_user(chat_id)
    first_name = message.from_user.first_name if message.from_user else ''
    await send_about(first_name, message)


@dp.callback_query(F.data == 'menu')
async def botmenu(callback: types.CallbackQuery):
    chat_id = callback.message.chat.id
    
    cursor.execute(
        'SELECT score FROM scores WHERE chat_id = ?',
        (chat_id,)
    )
    scores = cursor.fetchall()
    
    learned = sum(1 for (s,) in scores if s >= 3)
    total = len(phrases)

    await callback.answer()
    await callback.message.answer(
        f'📊 Статистика использования\n\n'
        f'✅ Изучено фраз: {learned}\n'
        f'📚 Всего фраз в базе: {total}\n\n'
        f'<b>*</b> <i>Чтобы изучить фразу, ее счет должен составлять 3 и более</i>\n',
        parse_mode='HTML',
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text='Начать тренировку', callback_data='training'),
                    InlineKeyboardButton(text='Про бота', callback_data='about'),
                ]
            ]
        )
    )


async def send_phrases(chat_id: int, reply_message: types.Message, instructions_intro: bool = False):
    #   Объяснение правил тренировки
    if instructions_intro:
        await reply_message.answer(
            '🏋️ <b>Тренировка началась!</b>\n'
            'Отправляй подходящий артикль: <b>a</b>, <b>the</b> или <b>-</b> <i>(нет артикля)</i>\n\n'
            'Чтобы закончить, напиши <b>/stop</b>.',
            parse_mode='HTML'
        )

    cursor.execute(
        'SELECT phrase_id, score FROM scores WHERE chat_id = ?',
        (chat_id,)
    )
    pairs = dict(cursor.fetchall())
    
    choosing_phrase = [p for p in phrases if p['id'] != prev_phrase.get(chat_id, [])]
    
    weights = []
    for p in choosing_phrase:
        phrase_id = p['id']
        score = pairs[phrase_id]
        weights.append(1 / score)

    phrase = random.choices(choosing_phrase, weights=weights, k=1)[0]
    
    asked[chat_id] = phrase
    prev_phrase[chat_id] = phrase['id']
    
    #   Сборка клавиатуры с ответами и кнопкой остановки тренировки
    ans_keyboard = [
            [
                InlineKeyboardButton(text='a', callback_data='ans:a'),
                InlineKeyboardButton(text='the', callback_data='ans:the'),
                InlineKeyboardButton(text='Без артикля', callback_data='ans:-'),
            ]
        ]
    stop_button = [
            [
                InlineKeyboardButton(text='Закончить тренировку', callback_data='stop')
            ]
        ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=ans_keyboard + stop_button)
    
    await reply_message.answer(
        f'📔 Выбери артикль для этой фразы:\n'
        f'{phrase["question"]}\n'
        f'<i>(счет фразы: <b>{pairs[phrase["id"]]}</b>)</i>\n\n',
        parse_mode='HTML',
        reply_markup=keyboard
    )


@dp.callback_query(F.data == 'training')
async def start_training(callback: types.CallbackQuery):
    chat_id = callback.message.chat.id
    await init_user(chat_id)
    instructions_intro = chat_id not in asked
    await callback.answer()
    await send_phrases(chat_id, callback.message, instructions_intro=instructions_intro)


@dp.callback_query(F.data == 'stop')
async def stop_training(callback: types.CallbackQuery):
    chat_id = callback.message.chat.id
    asked.pop(chat_id, None)

    await callback.answer()
    await botmenu(callback)


@dp.callback_query(F.data.startswith('ans:'))
async def answering(callback: types.CallbackQuery):
    chat_id = callback.message.chat.id
    
    phrase = asked.get(chat_id)
    if not phrase:
        await callback.answer('Вопрос уже неактуален')
        return

    user_answer = callback.data.split(':', 1)[1]

    if user_answer == phrase['answer']:
        await callback.answer()
        await callback.message.answer(
            '✅ <b>Правильно!</b> Следующая фраза...',
            parse_mode='HTML'
        )

        prev_phrase[chat_id] = phrase['id']

        cursor.execute(
            'UPDATE scores SET score = score + 1 WHERE chat_id = ? AND phrase_id = ?',
            (chat_id, phrase['id'])
        )
        conn.commit()
    else:
        await callback.answer()
        await callback.message.answer(
            f'❌ <b>Неверно!</b> Правильный ответ был: <b>{phrase["answer"]}</b>',
            parse_mode='HTML'
        )

        cursor.execute(
            'UPDATE scores SET score = score - 1 WHERE chat_id = ? AND phrase_id = ? AND score > 1',
            (chat_id, phrase['id'])
        )
        conn.commit()
    
    await send_phrases(chat_id, callback.message)


async def main():
    try:
        await dp.start_polling(bot)
    finally:
        conn.close()


asyncio.run(main())