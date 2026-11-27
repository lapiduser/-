# -*- coding: utf-8 -*-
"""Школа грязнулек — тренажёр общения. Точка входа."""
import asyncio
import logging
import random

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import config
import database as db
import llm
from characters import CHARACTERS, get_character, mood_label

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

if not config.BOT_TOKEN:
    raise SystemExit("Не задана переменная окружения BOT_TOKEN — бот не может стартовать")

bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher()

GAME = {}  # chat_id -> состояние игры

INSULTS = [
    "дурак", "идиот", "дура", "тупая", "урод", "заткнись", "отвали",
    "бревно", "чушь", "бред", "отстань", "дебил", "кретин", "ненавижу",
]
APOLOGY_WORDS = ["извин", "прост", "сорян", "виноват", "прости", "пардон", "заслужить"]


def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="▶️ Играть", callback_data="play")],
        [InlineKeyboardButton(text="🏆 Мой прогресс", callback_data="progress")],
    ])


def levels_menu(unlocked: int):
    rows = []
    for c in CHARACTERS:
        if c["level"] <= unlocked:
            rows.append([InlineKeyboardButton(
                text=f'{c["emoji"]} Ур. {c["level"]}: {c["name"]} — {c["title"]}',
                callback_data=f"level:{c['id']}",
            )])
        else:
            rows.append([InlineKeyboardButton(
                text=f"🔒 Ур. {c['level']}: пройди предыдущий",
                callback_data="locked",
            )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    unlocked, wins, charm = db.get_user(message.from_user.id)
    await message.answer(
        "🌸 <b>Школа грязнулек</b>\n\n"
        "Тренажёр общения: у тебя три уровня и три девушки с разным характером.\n"
        "• За удачные фразы копятся <b>очки обаяния</b> ✨\n"
        "• За грубость падает <b>настроение</b> — догадайся извиниться, пока не закрылась 😤\n"
        "• Прошёл уровень — открывается следующий.\n\n"
        f"Твой прогресс: открытых уровней <b>{unlocked}</b>, побед <b>{wins}</b>, очков <b>{charm}</b> ✨",
        reply_markup=main_menu(),
    )


@dp.message(Command("ping"))
async def cmd_ping(message: Message):
    await message.answer("🩺 Проверяю нейронку...")
    msgs = [{"role": "user", "content": "Скажи ровно одно слово: готов"}]
    try:
        text, provider = llm._run_chain(msgs)
        await message.answer(f"✅ Нейронка отвечает! Провайдер: <b>{provider}</b>. Ответ: {text[:100]}")
    except Exception as e:
        await message.answer(f"❌ Нейронка не отвечает. Причина: <code>{str(e)[:300]}</code>\nПопробуй ещё раз через минуту или загляни в /debug")


@dp.message(Command("debug"))
async def cmd_debug(message: Message):
    lines = ["🩺 <b>Диагностика</b>"]
    lines.append(f"BOT_TOKEN: {'✅ задан' if config.BOT_TOKEN else '❌ не задан'}")
    lines.append(f"GIGA_AUTH_KEY: {'✅ задан' if config.GIGA_AUTH_KEY else '❌ не задан'}")
    lines.append(f"OPENROUTER_API_KEY: {'✅ задан' if config.OPENROUTER_API_KEY else '— не задан (запасной, можно без него)'}")
    lines.append(f"Цепочка провайдеров: {' -> '.join(config.LLM_PROVIDER_CHAIN)}")
    errs = llm.get_last_errors()
    if errs:
        lines.append("\n<b>Последние ошибки:</b>")
        for t, prov, txt in reversed(errs):
            lines.append(f"• [{t}] {prov}: {txt[:200]}")
    else:
        lines.append("Ошибок не зафиксировано.")
    await message.answer("\n".join(lines))


@dp.message(Command("leave"))
async def cmd_leave(message: Message):
    GAME.pop(message.chat.id, None)
    await message.answer("Вышел с уровня. Возвращайся — девушки ждут 😌", reply_markup=main_menu())


@dp.callback_query(F.data == "play")
async def cb_play(call: CallbackQuery):
    unlocked, _, _ = db.get_user(call.from_user.id)
    await call.message.edit_text("Выбирай уровень:", reply_markup=levels_menu(unlocked))
    await call.answer()


@dp.callback_query(F.data == "progress")
async def cb_progress(call: CallbackQuery):
    unlocked, wins, charm = db.get_user(call.from_user.id)
    await call.answer(f"Уровней открыто: {unlocked}/3, побед: {wins}, очков обаяния: {charm}", show_alert=True)


@dp.callback_query(F.data == "locked")
async def cb_locked(call: CallbackQuery):
    await call.answer("Сначала пройди предыдущий уровень 😉", show_alert=True)


@dp.callback_query(F.data.startswith("level:"))
async def cb_level(call: CallbackQuery):
    cid = call.data.split(":", 1)[1]
    char = get_character(cid)
    if not char:
        await call.answer("Нет такого уровня")
        return
    unlocked, _, _ = db.get_user(call.from_user.id)
    if char["level"] > unlocked:
        await call.answer("Уровень ещё закрыт", show_alert=True)
        return
    GAME[call.message.chat.id] = {
        "char": char,
        "mood": char["start_mood"],
        "charm": 0,
        "history": [("assistant", char["greeting"])],
        "closed": False,
    }
    await call.message.answer(
        f'{char["emoji"]} <b>Уровень {char["level"]}: {char["name"]}</b> ({char["title"]})\n'
        f'Настроение: {mood_label(char["start_mood"])} | Цель: набрать {char["points_to_win"]} очков обаяния ✨\n\n'
        f'{char["greeting"]}\n\n<i>(выйти с уровня — /leave)</i>'
    )
    await call.answer()


@dp.message(Command("reset"))
async def cmd_reset(message: Message):
    GAME.pop(message.chat.id, None)
    await message.answer("Сброшено. Начинаем заново?", reply_markup=main_menu())


@dp.message(F.text)
async def on_text(message: Message):
    st = GAME.get(message.chat.id)
    if not st:
        return  # не в игре — просто молчим
    char = st["char"]
    text = message.text
    low = text.lower()

    # --- обижена: принимаем только извинения ---
    if st["closed"]:
        if any(w in low for w in APOLOGY_WORDS):
            if random.random() < char["apology_forgive_chance"]:
                st["mood"] = 40
                st["closed"] = False
                try:
                    result = llm.ask_character(
                        char["system_prompt"], st["history"],
                        "(собеседник извинился за грубость)", st["mood"],
                    )
                    reply = (result.get("reply") or "").strip()
                except Exception:
                    reply = ""
                if not reply:
                    reply = random.choice(char["forgive_lines"])
                st["history"].append(("user", text))
                st["history"].append(("assistant", reply))
                await message.answer(f"{reply}\n\nНастроение: {mood_label(st['mood'])}")
            else:
                reply = random.choice(char["closed_lines"])
                st["history"].append(("user", text))
                st["history"].append(("assistant", reply))
                await message.answer(reply)
        else:
            await message.answer(random.choice(char["closed_lines"]))
        return

    # --- грубость ловит код, без нейронки ---
    if any(w in low for w in INSULTS):
        st["mood"] = max(0, st["mood"] - char["insult_sensitivity"])
        reply = random.choice(char["hurt_lines"])
        st["history"].append(("user", text))
        st["history"].append(("assistant", reply))
        if st["mood"] <= 0:
            st["closed"] = True
            await message.answer(f"{reply}\n\n{char['emoji']} Она закрылась 😤 Теперь её спасает только искреннее извинение!")
        else:
            await message.answer(f"{reply}\n\nНастроение: {mood_label(st['mood'])}")
        return

    # --- обычный ход ---
    try:
        result = llm.ask_character(char["system_prompt"], st["history"], text, st["mood"])
    except Exception as e:
        await message.answer(f"⚠️ Нейронка не ответила: <code>{str(e)[:250]}</code>\nПопробуй ещё раз или посмотри /ping")
        return

    reply = (result.get("reply") or "").strip() or random.choice(char["hurt_lines"])
    gained = int(result.get("charm", 1))
    if gained == 0:
        st["mood"] = max(0, st["mood"] - 2)
    st["charm"] += gained
    st["history"].append(("user", text))
    st["history"].append(("assistant", reply))

    # --- победа на уровне ---
    if st["charm"] >= char["points_to_win"]:
        review = ""
        try:
            review = llm.ask_review(char["name"], st["history"], st["charm"])
        except Exception:
            review = "Диалог прошёл неплохо: следи, чтобы вопросы были о ней, а не о тебе, и не перебивай."
        unlocked_before, _, _ = db.get_user(message.from_user.id)
        if char["level"] >= unlocked_before:
            db.complete_level(message.from_user.id, st["charm"])
        GAME.pop(message.chat.id, None)
        new_unlocked, wins, _ = db.get_user(message.from_user.id)
        tail = (
            f'Открыт уровень {new_unlocked}! {CHARACTERS[new_unlocked - 1]["emoji"]} {CHARACTERS[new_unlocked - 1]["name"]}'
            if new_unlocked > unlocked_before
            else "Ты прошёл всё! Можешь переигрывать уровни."
        )
        await message.answer(
            f"🏆 <b>Уровень {char['level']} пройден!</b>\n"
            f"Очков обаяния за диалог: <b>{st['charm']}</b> ✨\n\n"
            f"<b>Разбор от тренера:</b>\n{review}\n\n{tail}"
        )
        await message.answer("Что дальше?", reply_markup=main_menu())
        return

    await message.answer(f"{reply}\n\nНастроение: {mood_label(st['mood'])} | Очки обаяния: {st['charm']} ✨")


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
