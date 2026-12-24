# PUBG Teammates Finder

MVP-сайт для поиска тиммейтов в PUBG Mobile.

## Что есть

- Регистрация / логин
- Профили с рангом, KD, winrate, avg damage, режимами, языком, микро, регионом
- Поиск с фильтрами (ранг, KD, режим, язык, микро, онлайн, "ищу тим")
- Система репутации (лайки)
- Объявления "ищу тим"
- Онлайн-статус (по last_seen, 15 мин)
- Контакты: Discord / Telegram / PUBG ID

## Запуск локально

```bash
# Нужен Python 3.10+
pip install flask flask-login flask-sqlalchemy werkzeug

cd pubg_teammates
python app.py
```

Открой http://127.0.0.1:5000

**Демо-аккаунты** (пароль у всех `demo123`):
- ace_killer
- sniper_pro
- chill_player
- support_main
и другие

## Деплой (чтобы было онлайн)

Самый простой путь:

1. **Railway / Render / Fly.io** — залей папку, укажи `python app.py` или gunicorn.
2. Для продакшена поменяй `SECRET_KEY` в app.py.
3. Можно прикрутить PostgreSQL вместо SQLite (поменяй URI).

Пример с gunicorn:
```bash
pip install gunicorn
gunicorn -w 2 -b 0.0.0.0:5000 app:app
```

## Важно

- Статы игроки заполняют **сами**. Официального нормального API у PUBG Mobile почти нет.
- Это MVP. Модерации, банов, полноценного чата, верификации статов — нет.
- Если будешь пилить дальше — добавь капчу, rate-limit, админку.

Сделано жёстко и по делу.
