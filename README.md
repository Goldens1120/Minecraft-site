# Сайт Minecraft-сервера с чатом игроков

Тёмная тема, снег, анимированное меню, рамки, чат, цвет ника, привилегии.
Нужен только Python 3.8+, ничего устанавливать не надо.

## Запуск
    python server.py

Открой http://localhost:8000

При первом запуске создаётся аккаунт создателя **glitch**. Пароль появится в консоли и в файле `owner_password.txt`.
Войди, смени пароль в профиле и удали этот файл. Забыл пароль: `python server.py --reset-owner`.

## Как выдать привилегию
1. «Панель создателя» → создай привилегию (цвет, значок, рамка, права).
2. «Игроки» → выбери привилегию у нужного игрока.

Привилегии действуют на сайте. В самой игре они не выдаются.

## Общий сайт: бесплатно на PythonAnywhere
1. Зарегистрируйся на pythonanywhere.com (план Beginner).
2. Consoles → Bash: `git clone https://github.com/Goldens1120/Minecraft-site.git`
3. Web → Add a new web app → Manual configuration → любой Python 3.
4. Открой WSGI configuration file, удали всё и вставь (USERNAME замени на свой логин):

        import sys
        sys.path.insert(0, "/home/USERNAME/Minecraft-site")
        from wsgi import application

5. Reload. Сайт: https://USERNAME.pythonanywhere.com
6. Пароль glitch: вкладка Files → Minecraft-site/owner_password.txt

Бесплатный сайт раз в месяц нужно продлевать кнопкой на вкладке Web, иначе он отключится.
GitHub Pages не подойдёт: чату нужен сервер.
