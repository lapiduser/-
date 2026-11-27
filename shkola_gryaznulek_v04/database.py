# -*- coding: utf-8 -*-
"""SQLite-хранилище прогресса."""
import sqlite3

DB = "game.db"

def _conn():
    c = sqlite3.connect(DB)
    c.execute(
        "CREATE TABLE IF NOT EXISTS users ("
        " user_id INTEGER PRIMARY KEY,"
        " unlocked INTEGER DEFAULT 1,"
        " wins INTEGER DEFAULT 0,"
        " charm_total INTEGER DEFAULT 0)"
    )
    return c

def get_user(user_id: int):
    c = _conn()
    row = c.execute("SELECT unlocked, wins, charm_total FROM users WHERE user_id=?", (user_id,)).fetchone()
    c.close()
    if row is None:
        c = _conn()
        c.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        c.commit()
        c.close()
        return (1, 0, 0)
    return row

def complete_level(user_id: int, charm_gained: int):
    unlocked, wins, charm_total = get_user(user_id)
    unlocked = min(unlocked + 1, 3)
    c = _conn()
    c.execute(
        "UPDATE users SET unlocked=?, wins=?, charm_total=? WHERE user_id=?",
        (unlocked, wins + 1, charm_total + charm_gained, user_id),
    )
    c.commit()
    c.close()

def add_charm(user_id: int, charm: int):
    unlocked, wins, charm_total = get_user(user_id)
    c = _conn()
    c.execute("UPDATE users SET charm_total=? WHERE user_id=?", (charm_total + charm, user_id))
    c.commit()
    c.close()
