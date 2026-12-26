import asyncio
import json
import random
import os
import sqlite3
import html

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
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


@dp.message(Command('start'))
async def start(message: types.Message):
    rows = [(message.chat.id, item['id'], 1) for item in phrases]
    cursor.executemany(
        'INSERT OR IGNORE INTO scores VALUES (?, ?, ?)', 
        rows
    )
    conn.commit()

    user_name = html.escape(message.from_user.first_name)
    await message.answer(      
        f'<b>Привет, {user_name}!</b>\n\n'
        'Этот бот поможет натренировать английские артикли (<b>a</b>, <b>the</b> и <b>нулевой артикль</b>).\n'
        'Как это работает:\n'
        '1. Тебе приходит фраза с пропуском.\n'
        '2. Ты выбираешь нужный артикль (или не подставляешь вовсе).\n'
        '3. За верный ответ ты <b>получаешь</b> балл, а за ошибку – <b>теряешь</b> '
        '<i>(и эта фраза будет попадаться чаще, чтобы ты её точно запомнил).</i>\n\n'
        'Посмотреть свой прогресс можно по команде <b>/stats.</b>\n'
        'Чтобы начать, напиши <b>/phrases</b>.',
        parse_mode='HTML'
    )


@dp.message(Command('stats'))
async def stats(message: types.Message):
    cursor.execute(
        'SELECT score FROM scores WHERE chat_id = ?',
        (message.chat.id,)
    )
    scores = cursor.fetchall()

    learned = sum(1 for (s,) in scores if s >= 3)
    total = len(phrases)
    
    await message.answer(
        f'📊 Статистика использования\n\n'
        f'✅ Изучено фраз: {learned}\n'
        f'📚 Всего фраз в базе: {total}\n\n'
        f'<b>*</b> <i>Чтобы изучить фразу, ее счет должен составлять 3 и более</i>',
        parse_mode='HTML'
    )


@dp.message(Command('phrases'))
async def send_phrases(message: types.Message):
#   Объяснение правил тренировки
    if message.chat.id not in asked:
        await message.answer(
            '🏋️ <b>Тренировка началась!</b>\n'
            'Отправляй подходящий артикль: <b>a</b>, <b>the</b> или <b>-</b> <i>(нет артикля)</i>\n\n'
            'Чтобы закончить, напиши <b>/stop</b>.',
            parse_mode='HTML'
        )

    cursor.execute(
        'SELECT phrase_id, score FROM scores WHERE chat_id = ?',
        (message.chat.id,)
    )
    pairs = dict(cursor.fetchall())
    
    choosing_phrase = [p for p in phrases if p['id'] != prev_phrase.get(message.chat.id, [])]
    
    weights = []
    for p in choosing_phrase:
        phrase_id = p['id']
        score = pairs[phrase_id]
        weights.append(1 / score)

    phrase = random.choices(choosing_phrase, weights=weights, k=1)[0]
    
    asked[message.chat.id] = phrase
    prev_phrase[message.chat.id] = phrase["id"]
    await message.answer(
        f'📔 Выбери артикль для этой фразы:\n'
        f'"{phrase["question"]}"\n'
        f'<i>(счет фразы: <b>{pairs[phrase['id']]}</b>)</i>\n\n'
        f'Варианты ответа: <b>a</b>, <b>the</b>, <b>-</b>',
        parse_mode='HTML'
    )


@dp.message(Command('stop'))
async def stop_training(message: types.Message):
    if message.chat.id in asked:
        await message.answer(
            'Хорошо! Если хочешь продолжить, напиши <b>/phrases</b>.',
            parse_mode='HTML'
        )
        del asked[message.chat.id]
    else:
        await message.answer(
            '❌ Сейчас нет активной тренировки.\n'
            'Напиши <b>/phrases</b>, чтобы начать.',
            parse_mode='HTML'
        )


@dp.message()
async def answering(message: types.Message):
    phrase = asked.get(message.chat.id)
    if message.chat.id in asked:
        if message.text == None:
            await message.answer(
                'Пришли ответ текстом: <b>a</b>, <b>the</b>, <b>-</b>',
                parse_mode='HTML'
            )
            return

        elif message.text.strip().lower() == phrase['answer']:
            await message.answer(
                '✅ <b>Правильно!</b> Следующая фраза...',
                parse_mode='HTML'
            )
            prev_phrase[message.chat.id] = phrase['id']
            cursor.execute(
                'UPDATE scores SET score = score + 1 WHERE chat_id = ? AND phrase_id = ?',
                (message.chat.id, phrase['id'])
            )
            conn.commit()
        else:
            await message.answer(
                f'❌ <b>Неверно!</b> Правильный ответ был: <b>{phrase["answer"]}</b>',
                parse_mode='HTML'
            )
            cursor.execute(
                'UPDATE scores SET score = score - 1 WHERE chat_id = ? AND phrase_id = ? AND score > 1',
                (message.chat.id, phrase['id'])
            )
            conn.commit()

        await send_phrases(message)
    else:
        await message.answer(
            'Сначала получи фразу: <b>/phrases</b>', 
            parse_mode='HTML'
        )


async def main():
    try:
        await dp.start_polling(bot)
    finally:
        conn.close()


asyncio.run(main())