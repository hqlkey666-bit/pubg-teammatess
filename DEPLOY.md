# Как выкатить сайт в онлайн

Самый простой бесплатный вариант — **Render**.

---

## Вариант 1: Render (рекомендую)

1. Зарегистрируйся на https://render.com (можно через GitHub)

2. Залей папку `pubg_teammates` на GitHub:
   - Создай репозиторий
   - Загрузи все файлы из папки (app.py, templates, requirements.txt, Procfile)

3. В Render:
   - **New** → **Web Service**
   - Подключи свой GitHub-репозиторий
   - Настройки:
     - **Runtime**: Python 3
     - **Build Command**: `pip install -r requirements.txt`
     - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2`
   - Добавь Environment Variable:
     - `SECRET_KEY` = любой длинный рандомный текст (например `kf9s2jdh28sjd92ks`)

4. Жми **Create Web Service**

5. Через 2–5 минут получишь ссылку вида:
   `https://твой-сайт.onrender.com`

Готово. Сайт в онлайне.

> Бесплатный план Render засыпает после ~15 мин без трафика. Первый заход после сна может грузиться 30–60 сек — это нормально.

---

## Вариант 2: Railway

1. https://railway.app
2. New Project → Deploy from GitHub
3. Выбери репозиторий
4. Variables → добавь `SECRET_KEY`
5. Railway сам подхватит Procfile

---

## Вариант 3: PythonAnywhere

1. https://www.pythonanywhere.com
2. Загрузи файлы через Files
3. Web → Add new web app → Flask
4. Укажи путь к `app.py`
5. Reload

Удобно, но чуть больше кликов.

---

## Важно

- SQLite на бесплатном хостинге **может сбрасываться** при редеплое. Для серьёзного проекта потом лучше PostgreSQL.
- Смени `SECRET_KEY` — не оставляй дефолтный.
- Демо-аккаунты: `ace_killer` / `demo123`

---

## Почта для сброса пароля (код на email)

На Render → Environment добавь переменные (пример для Gmail):

| Key | Value |
|-----|--------|
| MAIL_SERVER | smtp.gmail.com |
| MAIL_PORT | 587 |
| MAIL_USE_TLS | 1 |
| MAIL_USERNAME | твой@gmail.com |
| MAIL_PASSWORD | пароль приложения Google |
| MAIL_DEFAULT_SENDER | твой@gmail.com |

### Как получить пароль приложения Gmail
1. Включи 2FA в Google-аккаунте
2. https://myaccount.google.com/apppasswords
3. Создай пароль для «Почта» → скопируй 16 символов в MAIL_PASSWORD

Без этих переменных код на почту **не уйдёт**.
