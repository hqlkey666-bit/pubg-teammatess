from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import os
import secrets
import smtplib
from email.message import EmailMessage

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'pubg-teammates-secret-key-change-me-in-prod-2026')
# SQLite: на хостинге пишем в /tmp или рядом с app, локально — рядом с файлом
_db_path = os.environ.get('DATABASE_URL')
if _db_path and _db_path.startswith('postgres'):
    app.config['SQLALCHEMY_DATABASE_URI'] = _db_path
else:
    _data_dir = os.environ.get('DATA_DIR', os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(_data_dir, exist_ok=True)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(_data_dir, 'pubg_teammates.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Сначала залогинься, бро'

# ==================== MODELS ====================

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    pubg_id = db.Column(db.String(50), default='')
    display_name = db.Column(db.String(50), default='')
    
    # Stats
    rank = db.Column(db.String(30), default='Bronze')  # Bronze, Silver, Gold, Platinum, Diamond, Crown, Ace, Conqueror
    kd = db.Column(db.Float, default=0.0)
    winrate = db.Column(db.Float, default=0.0)
    avg_damage = db.Column(db.Integer, default=0)
    
    # Preferences
    preferred_modes = db.Column(db.String(100), default='Squad')  # Solo, Duo, Squad, TPP, FPP
    language = db.Column(db.String(30), default='Русский')
    has_mic = db.Column(db.Boolean, default=False)
    region = db.Column(db.String(30), default='EU')
    
    # Status
    looking_for_team = db.Column(db.Boolean, default=True)
    bio = db.Column(db.Text, default='')
    discord = db.Column(db.String(50), default='')
    telegram = db.Column(db.String(50), default='')
    email = db.Column(db.String(120), default='')
    
    # Password reset
    reset_token = db.Column(db.String(64), default='')
    reset_token_expires = db.Column(db.DateTime, nullable=True)
    
    # Reputation
    reputation = db.Column(db.Integer, default=0)
    
    # Meta
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    likes_received = db.relationship('Like', foreign_keys='Like.to_user_id', backref='to_user', lazy='dynamic')
    likes_given = db.relationship('Like', foreign_keys='Like.from_user_id', backref='from_user', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def is_online(self):
        if not self.last_seen:
            return False
        return datetime.utcnow() - self.last_seen < timedelta(minutes=15)

    def update_last_seen(self):
        self.last_seen = datetime.utcnow()
        db.session.commit()

    def create_reset_code(self):
        """6-значный код, живёт 15 минут."""
        code = f'{secrets.randbelow(1000000):06d}'
        self.reset_token = code
        self.reset_token_expires = datetime.utcnow() + timedelta(minutes=15)
        db.session.commit()
        return code

    def clear_reset_token(self):
        self.reset_token = ''
        self.reset_token_expires = None
        db.session.commit()

    def is_reset_code_valid(self, code):
        if not self.reset_token or not self.reset_token_expires:
            return False
        if str(self.reset_token) != str(code).strip():
            return False
        if datetime.utcnow() > self.reset_token_expires:
            return False
        return True


class Like(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    to_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('from_user_id', 'to_user_id', name='unique_like'),)


class TeamPost(db.Model):
    """Посты 'ищу тиммейтов'"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default='')
    mode = db.Column(db.String(30), default='Squad')
    rank_needed = db.Column(db.String(30), default='Any')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='posts')


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))



# ==================== HELPERS + I18N ====================

RANKS = ['Bronze', 'Silver', 'Gold', 'Platinum', 'Diamond', 'Crown', 'Ace', 'Ace Master', 'Ace Dominator', 'Conqueror']
MODES = ['Solo', 'Duo', 'Squad', 'TPP', 'FPP', 'Ranked', 'Metro Royal']
LANGUAGES = ['Русский', 'English', 'Українська', 'Қазақша', 'Español', 'Português', 'Other']
REGIONS = ['EU', 'NA', 'AS', 'SA', 'ME', 'AF', 'KR/JP']

SITE_LANGS = {
    'ru': 'Русский',
    'en': 'English',
}

# UI translations
T = {
    'ru': {
        'nav_search': 'Поиск',
        'nav_looking': 'Ищу тим',
        'nav_create': 'Создать пост',
        'nav_login': 'Войти',
        'nav_register': 'Регистрация',
        'nav_logout': 'Выйти',
        'nav_profile': 'Профиль',
        'home_title': 'Найди тиммейтов',
        'home_sub': 'Фильтры по рангу, KD, микро, языку. Репутация от реальных игроков.',
        'home_online': 'онлайн сейчас',
        'home_total': 'всего игроков',
        'home_search_btn': 'Искать тиммейтов',
        'home_create_btn': 'Я ищу тим',
        'home_register_btn': 'Зарегистрироваться',
        'create_profile': 'Создать свой профиль',
        'create_profile_hint': 'Свой ник, ранг, KD, микро — не демо, а ты.',
        'home_posts': 'Свежие объявления',
        'home_top': 'Топ по репутации (ищут тим)',
        'home_empty': 'Пока никого нет. Будь первым.',
        'search_title': 'Поиск тиммейтов',
        'filters': 'Фильтры',
        'filter_nick': 'Поиск по нику',
        'filter_rank_from': 'Ранг от',
        'filter_rank_to': 'Ранг до',
        'filter_kd': 'KD минимум',
        'filter_mode': 'Режим',
        'filter_lang': 'Язык',
        'filter_region': 'Регион',
        'filter_mic': 'Микрофон',
        'filter_any': 'Любой',
        'filter_mic_any': 'Не важно',
        'filter_mic_yes': 'Есть микро',
        'filter_mic_no': 'Без микро',
        'filter_looking': 'Только кто ищет тим',
        'filter_online': 'Только онлайн',
        'filter_apply': 'Применить',
        'filter_reset': 'Сбросить',
        'found': 'Найдено',
        'players': 'игроков',
        'profile_btn': 'Профиль',
        'no_results': 'Никого не нашли по этим фильтрам.',
        'no_results2': 'Ослабь критерии или зарегистрируйся сам.',
        'posts_title': 'Объявления «Ищу тим»',
        'posts_create': 'Создать',
        'posts_empty': 'Пока пусто. Создай первое объявление.',
        'delete': 'Удалить',
        'delete_confirm': 'Удалить объявление?',
        'need_rank': 'Нужен ранг',
        'create_title': 'Я ищу тиммейтов',
        'create_heading': 'Заголовок',
        'create_desc': 'Описание',
        'create_mode': 'Режим',
        'create_rank': 'Минимальный ранг',
        'create_publish': 'Опубликовать',
        'cancel': 'Отмена',
        'login_title': 'Вход',
        'login_nick': 'Ник',
        'login_pass': 'Пароль',
        'login_btn': 'Войти',
        'login_no_acc': 'Нет аккаунта?',
        'reg_title': 'Регистрация',
        'reg_nick': 'Ник (логин)',
        'reg_display': 'Отображаемое имя',
        'reg_pass': 'Пароль',
        'reg_btn': 'Создать аккаунт',
        'reg_has_acc': 'Уже есть?',
        'edit_title': 'Редактировать профиль',
        'edit_main': 'Основное',
        'edit_prefs': 'Предпочтения',
        'edit_about': 'О себе и контакты',
        'edit_save': 'Сохранить',
        'edit_bio': 'Био (до 500 символов)',
        'edit_modes': 'Режимы (можно несколько)',
        'edit_mic': 'Есть микрофон',
        'edit_looking': 'Сейчас ищу тиммейтов',
        'rep': 'репутация',
        'online': 'Онлайн',
        'offline': 'Был(а)',
        'contacts': 'Контакты',
        'no_contacts': 'Контакты не указаны',
        'about': 'О игроке',
        'modes': 'Режимы',
        'lang': 'Язык',
        'region': 'Регион',
        'mic': 'Микро',
        'mic_yes': 'Есть',
        'mic_no': 'Нет',
        'looking_team': 'Ищет тим',
        'yes': 'Да',
        'no': 'Нет',
        'no_bio': 'Био не заполнено',
        'player_posts': 'Объявления игрока',
        'like': 'Поставить лайк',
        'unlike': 'Убрать лайк',
        'edit_profile': 'Редактировать',
        'footer': 'PUBG Teammates Finder — MVP для поиска тиммейтов',
        'footer2': 'Данные игроки заполняют сами. Официального API нет — живём с этим.',
        'any_rank': 'Любой',
    },
    'en': {
        'nav_search': 'Search',
        'nav_looking': 'Looking for team',
        'nav_create': 'Create post',
        'nav_login': 'Login',
        'nav_register': 'Sign up',
        'nav_logout': 'Logout',
        'nav_profile': 'Profile',
        'home_title': 'Find teammates',
        'home_sub': 'Filter by rank, KD, mic, language. Reputation from real players.',
        'home_online': 'online now',
        'home_total': 'total players',
        'home_search_btn': 'Search teammates',
        'home_create_btn': 'I need a team',
        'home_register_btn': 'Sign up',
        'create_profile': 'Create your profile',
        'create_profile_hint': 'Your nick, rank, KD, mic — not a demo, you.',
        'home_posts': 'Latest posts',
        'home_top': 'Top by reputation (looking for team)',
        'home_empty': 'Nobody here yet. Be the first.',
        'search_title': 'Search teammates',
        'filters': 'Filters',
        'filter_nick': 'Search by nick',
        'filter_rank_from': 'Rank from',
        'filter_rank_to': 'Rank to',
        'filter_kd': 'Min KD',
        'filter_mode': 'Mode',
        'filter_lang': 'Language',
        'filter_region': 'Region',
        'filter_mic': 'Microphone',
        'filter_any': 'Any',
        'filter_mic_any': 'Does not matter',
        'filter_mic_yes': 'Has mic',
        'filter_mic_no': 'No mic',
        'filter_looking': 'Only looking for team',
        'filter_online': 'Online only',
        'filter_apply': 'Apply',
        'filter_reset': 'Reset',
        'found': 'Found',
        'players': 'players',
        'profile_btn': 'Profile',
        'no_results': 'No players match these filters.',
        'no_results2': 'Relax the filters or sign up yourself.',
        'posts_title': 'Looking for team posts',
        'posts_create': 'Create',
        'posts_empty': 'Empty for now. Create the first post.',
        'delete': 'Delete',
        'delete_confirm': 'Delete this post?',
        'need_rank': 'Rank needed',
        'create_title': 'Looking for teammates',
        'create_heading': 'Title',
        'create_desc': 'Description',
        'create_mode': 'Mode',
        'create_rank': 'Min rank',
        'create_publish': 'Publish',
        'cancel': 'Cancel',
        'login_title': 'Login',
        'login_nick': 'Username',
        'login_pass': 'Password',
        'login_btn': 'Login',
        'login_no_acc': 'No account?',
        'reg_title': 'Sign up',
        'reg_nick': 'Username',
        'reg_display': 'Display name',
        'reg_pass': 'Password',
        'reg_btn': 'Create account',
        'reg_has_acc': 'Already have one?',
        'edit_title': 'Edit profile',
        'edit_main': 'Main',
        'edit_prefs': 'Preferences',
        'edit_about': 'About & contacts',
        'edit_save': 'Save',
        'edit_bio': 'Bio (max 500 chars)',
        'edit_modes': 'Modes (multiple ok)',
        'edit_mic': 'Has microphone',
        'edit_looking': 'Currently looking for team',
        'rep': 'reputation',
        'online': 'Online',
        'offline': 'Last seen',
        'contacts': 'Contacts',
        'no_contacts': 'No contacts listed',
        'about': 'About player',
        'modes': 'Modes',
        'lang': 'Language',
        'region': 'Region',
        'mic': 'Mic',
        'mic_yes': 'Yes',
        'mic_no': 'No',
        'looking_team': 'Looking for team',
        'yes': 'Yes',
        'no': 'No',
        'no_bio': 'Bio is empty',
        'player_posts': 'Player posts',
        'like': 'Like',
        'unlike': 'Remove like',
        'edit_profile': 'Edit',
        'footer': 'PUBG Teammates Finder — MVP for finding teammates',
        'footer2': 'Players fill in their own stats. No official API — dealing with it.',
        'any_rank': 'Any',
    },
}

RANK_LABELS_I18N = {
    'ru': {
        'Bronze': 'Бронза', 'Silver': 'Серебро', 'Gold': 'Золото', 'Platinum': 'Платина',
        'Diamond': 'Алмаз', 'Crown': 'Корона', 'Ace': 'Ас',
        'Ace Master': 'Ас-Мастер', 'Ace Dominator': 'Ас-Доминатор',
        'Conqueror': 'Завоеватель',
    },
    'en': {
        'Bronze': 'Bronze', 'Silver': 'Silver', 'Gold': 'Gold', 'Platinum': 'Platinum',
        'Diamond': 'Diamond', 'Crown': 'Crown', 'Ace': 'Ace',
        'Ace Master': 'Ace Master', 'Ace Dominator': 'Ace Dominator',
        'Conqueror': 'Conqueror',
    },
}

MODE_LABELS_I18N = {
    'ru': {
        'Solo': 'Соло', 'Duo': 'Дуо', 'Squad': 'Сквад', 'TPP': 'TPP', 'FPP': 'FPP',
        'Ranked': 'Ранкед', 'Metro Royal': 'Metro Royal',
    },
    'en': {
        'Solo': 'Solo', 'Duo': 'Duo', 'Squad': 'Squad', 'TPP': 'TPP', 'FPP': 'FPP',
        'Ranked': 'Ranked', 'Metro Royal': 'Metro Royal',
    },
}

def get_lang():
    from flask import session
    lang = session.get('lang', 'ru')
    if lang not in T:
        lang = 'ru'
    return lang

def _(key):
    lang = get_lang()
    return T.get(lang, T['ru']).get(key, T['en'].get(key, key))

def rank_label(rank):
    lang = get_lang()
    return RANK_LABELS_I18N.get(lang, RANK_LABELS_I18N['en']).get(rank, rank)

def mode_label(mode):
    lang = get_lang()
    return MODE_LABELS_I18N.get(lang, MODE_LABELS_I18N['en']).get(mode, mode)

def rank_labels_map():
    lang = get_lang()
    return RANK_LABELS_I18N.get(lang, RANK_LABELS_I18N['en'])

def mode_labels_map():
    lang = get_lang()
    return MODE_LABELS_I18N.get(lang, MODE_LABELS_I18N['en'])

def rank_index(rank):
    try:
        return RANKS.index(rank)
    except Exception:
        return 0



def send_reset_email(to_email, code, username):
    """Отправка кода на почту. Настройки через env на Render."""
    host = os.environ.get('MAIL_SERVER', '').strip()
    port = int(os.environ.get('MAIL_PORT', '587'))
    user = os.environ.get('MAIL_USERNAME', '').strip()
    password = os.environ.get('MAIL_PASSWORD', '').strip()
    sender = os.environ.get('MAIL_DEFAULT_SENDER', user or 'noreply@pubg-teammates.app').strip()
    use_tls = os.environ.get('MAIL_USE_TLS', '1') == '1'

    if not host or not user or not password:
        return False, 'Почта не настроена на сервере (MAIL_SERVER / MAIL_USERNAME / MAIL_PASSWORD).'

    msg = EmailMessage()
    msg['Subject'] = 'Код восстановления пароля — PUBG Teammates'
    msg['From'] = sender
    msg['To'] = to_email
    msg.set_content(
        f'Привет, {username}!\n\n'
        f'Код для сброса пароля: {code}\n\n'
        f'Код действует 15 минут.\n'
        f'Если это не ты — просто игнорируй письмо.\n\n'
        f'PUBG Teammates'
    )
    try:
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            if use_tls:
                smtp.starttls()
            smtp.login(user, password)
            smtp.send_message(msg)
        return True, 'ok'
    except Exception as e:
        return False, str(e)


# ==================== ROUTES ====================

@app.context_processor
def inject_i18n():
    return {
        '_': _,
        'rank_label': rank_label,
        'mode_label': mode_label,
        'RANK_LABELS': rank_labels_map(),
        'MODE_LABELS': mode_labels_map(),
        'ranks': RANKS,
        'modes': MODES,
        'site_langs': SITE_LANGS,
        'current_lang': get_lang(),
    }

@app.route('/set_lang/<lang_code>')
def set_lang(lang_code):
    from flask import session
    if lang_code in SITE_LANGS:
        session['lang'] = lang_code
    next_url = request.args.get('next') or request.referrer or url_for('index')
    return redirect(next_url)

@app.before_request
def update_activity():
    if current_user.is_authenticated:
        current_user.last_seen = datetime.utcnow()
        db.session.commit()


@app.route('/')
def index():
    # Топ по репутации + кто ищет тим
    top_players = User.query.filter(User.looking_for_team == True).order_by(User.reputation.desc()).limit(12).all()
    recent_posts = TeamPost.query.filter_by(is_active=True).order_by(TeamPost.created_at.desc()).limit(8).all()
    online_count = User.query.filter(User.last_seen >= datetime.utcnow() - timedelta(minutes=15)).count()
    total_users = User.query.count()
    return render_template('index.html', 
                           top_players=top_players, 
                           recent_posts=recent_posts,
                           online_count=online_count,
                           total_users=total_users,
                           ranks=RANKS)


@app.route('/search')
def search():
    # Фильтры
    rank_min = request.args.get('rank_min', '')
    rank_max = request.args.get('rank_max', '')
    kd_min = request.args.get('kd_min', type=float)
    mode = request.args.get('mode', '')
    language = request.args.get('language', '')
    has_mic = request.args.get('has_mic', '')
    region = request.args.get('region', '')
    looking = request.args.get('looking', '1')  # по умолчанию кто ищет
    online_only = request.args.get('online', '')
    q = request.args.get('q', '').strip()
    
    query = User.query
    
    if looking == '1':
        query = query.filter(User.looking_for_team == True)
    
    if rank_min:
        idx = rank_index(rank_min)
        query = query.filter(User.rank.in_(RANKS[idx:]))
    if rank_max:
        idx = rank_index(rank_max)
        query = query.filter(User.rank.in_(RANKS[:idx+1]))
    
    if kd_min is not None:
        query = query.filter(User.kd >= kd_min)
    
    if mode:
        query = query.filter(User.preferred_modes.contains(mode))
    
    if language:
        query = query.filter(User.language == language)
    
    if has_mic == '1':
        query = query.filter(User.has_mic == True)
    elif has_mic == '0':
        query = query.filter(User.has_mic == False)
    
    if region:
        query = query.filter(User.region == region)
    
    if online_only == '1':
        query = query.filter(User.last_seen >= datetime.utcnow() - timedelta(minutes=15))
    
    if q:
        query = query.filter(
            db.or_(
                User.username.ilike(f'%{q}%'),
                User.display_name.ilike(f'%{q}%'),
                User.pubg_id.ilike(f'%{q}%')
            )
        )
    
    players = query.order_by(User.reputation.desc(), User.last_seen.desc()).limit(50).all()
    
    return render_template('search.html',
                           players=players,
                           ranks=RANKS,
                           modes=MODES,
                           languages=LANGUAGES,
                           regions=REGIONS,
                           filters=request.args)


@app.route('/player/<int:user_id>')
def player_profile(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash('Игрок не найден', 'error')
        return redirect(url_for('search'))
    
    already_liked = False
    if current_user.is_authenticated:
        already_liked = Like.query.filter_by(from_user_id=current_user.id, to_user_id=user.id).first() is not None
    
    posts = TeamPost.query.filter_by(user_id=user.id, is_active=True).order_by(TeamPost.created_at.desc()).all()
    
    return render_template('profile.html', player=user, already_liked=already_liked, posts=posts)


@app.route('/like/<int:user_id>', methods=['POST'])
@login_required
def like_player(user_id):
    if user_id == current_user.id:
        flash('Самолайк — это слабо', 'error')
        return redirect(url_for('player_profile', user_id=user_id))
    
    existing = Like.query.filter_by(from_user_id=current_user.id, to_user_id=user_id).first()
    if existing:
        # Убрать лайк
        db.session.delete(existing)
        target = db.session.get(User, user_id)
        if target:
            target.reputation = max(0, target.reputation - 1)
        db.session.commit()
        flash('Лайк убран', 'info')
    else:
        like = Like(from_user_id=current_user.id, to_user_id=user_id)
        db.session.add(like)
        target = db.session.get(User, user_id)
        if target:
            target.reputation += 1
        db.session.commit()
        flash('Лайк поставлен 👍', 'success')
    
    return redirect(url_for('player_profile', user_id=user_id))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '')
        display_name = request.form.get('display_name', '').strip()
        
        if not username or not password:
            flash('Заполни ник и пароль', 'error')
            return redirect(url_for('register'))
        
        if User.query.filter_by(username=username).first():
            flash('Такой ник уже занят', 'error')
            return redirect(url_for('register'))
        
        email = request.form.get('email', '').strip().lower()
        user = User(
            username=username,
            display_name=display_name or username,
            email=email,
            looking_for_team=True,
            language='Русский',
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        login_user(user, remember=True)
        flash('Профиль создан! Заполни ранг, KD и контакты — и тебя найдут в поиске.', 'success')
        return redirect(url_for('edit_profile'))
    
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '')
        
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user, remember=True)
            user.update_last_seen()
            flash(f'С возвращением, {user.display_name or user.username}', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('index'))
        
        flash('Неверный логин или пароль', 'error')
    
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Вышел', 'info')
    return redirect(url_for('index'))


@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        login = request.form.get('login', '').strip().lower()
        if not login:
            flash('Введи ник или email', 'error')
            return redirect(url_for('forgot_password'))

        user = User.query.filter(
            db.or_(User.username == login, User.email == login)
        ).first()

        if not user:
            flash('Аккаунт не найден', 'error')
            return redirect(url_for('forgot_password'))

        if not user.email:
            flash('К аккаунту не привязан email. Укажи почту в профиле, пока помнишь пароль.', 'error')
            return redirect(url_for('forgot_password'))

        code = user.create_reset_code()
        ok, err = send_reset_email(user.email, code, user.display_name or user.username)
        if not ok:
            # Без настроенной почты — не светим код в проде, но для отладки пишем в лог
            app.logger.error('Mail send failed: %s', err)
            flash(
                'Не удалось отправить письмо. Админ должен настроить MAIL_* на сервере. '
                f'Техническая ошибка: {err}',
                'error'
            )
            return redirect(url_for('forgot_password'))

        # Маскируем email: q***@gmail.com
        em = user.email
        if '@' in em:
            name, domain = em.split('@', 1)
            masked = (name[0] + '***' if name else '***') + '@' + domain
        else:
            masked = '***'
        flash(f'Код отправлен на {masked}. Проверь почту (и спам). Код живёт 15 минут.', 'success')
        return redirect(url_for('reset_password'))

    return render_template('forgot_password.html')


@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        login = request.form.get('login', '').strip().lower()
        code = request.form.get('code', '').strip()
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')

        if not login or not code:
            flash('Введи ник/email и код из письма', 'error')
            return redirect(url_for('reset_password'))

        user = User.query.filter(
            db.or_(User.username == login, User.email == login)
        ).first()

        if not user or not user.is_reset_code_valid(code):
            flash('Неверный код или срок истёк. Запроси новый.', 'error')
            return redirect(url_for('forgot_password'))

        if not password or len(password) < 4:
            flash('Пароль слишком короткий (минимум 4 символа)', 'error')
            return redirect(url_for('reset_password'))
        if password != password2:
            flash('Пароли не совпадают', 'error')
            return redirect(url_for('reset_password'))

        user.set_password(password)
        user.clear_reset_token()
        flash('Пароль изменён. Теперь войди.', 'success')
        return redirect(url_for('login'))

    return render_template('reset_password.html')


@app.route('/edit_profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if request.method == 'POST':
        current_user.display_name = request.form.get('display_name', '').strip() or current_user.username
        current_user.pubg_id = request.form.get('pubg_id', '').strip()
        current_user.rank = request.form.get('rank', 'Bronze')
        current_user.kd = float(request.form.get('kd') or 0)
        current_user.winrate = float(request.form.get('winrate') or 0)
        current_user.avg_damage = int(request.form.get('avg_damage') or 0)
        
        modes = request.form.getlist('modes')
        current_user.preferred_modes = ','.join(modes) if modes else 'Squad'
        
        current_user.language = request.form.get('language', 'Русский')
        current_user.has_mic = request.form.get('has_mic') == 'on'
        current_user.region = request.form.get('region', 'EU')
        current_user.looking_for_team = request.form.get('looking_for_team') == 'on'
        current_user.bio = request.form.get('bio', '').strip()[:500]
        current_user.discord = request.form.get('discord', '').strip()
        current_user.telegram = request.form.get('telegram', '').strip()
        current_user.email = request.form.get('email', '').strip().lower()
        
        db.session.commit()
        flash('Профиль обновлён', 'success')
        return redirect(url_for('player_profile', user_id=current_user.id))
    
    return render_template('edit_profile.html', 
                           ranks=RANKS, modes=MODES, languages=LANGUAGES, regions=REGIONS)


@app.route('/create_post', methods=['GET', 'POST'])
@login_required
def create_post():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        mode = request.form.get('mode', 'Squad')
        rank_needed = request.form.get('rank_needed', 'Any')
        
        if not title:
            flash('Напиши заголовок', 'error')
            return redirect(url_for('create_post'))
        
        post = TeamPost(
            user_id=current_user.id,
            title=title,
            description=description,
            mode=mode,
            rank_needed=rank_needed
        )
        db.session.add(post)
        current_user.looking_for_team = True
        db.session.commit()
        flash('Пост создан', 'success')
        return redirect(url_for('index'))
    
    return render_template('create_post.html', modes=MODES, ranks=RANKS)


@app.route('/posts')
def posts_list():
    posts = TeamPost.query.filter_by(is_active=True).order_by(TeamPost.created_at.desc()).limit(30).all()
    return render_template('posts.html', posts=posts)


@app.route('/delete_post/<int:post_id>', methods=['POST'])
@login_required
def delete_post(post_id):
    post = db.session.get(TeamPost, post_id)
    if not post:
        flash('Объявление не найдено', 'error')
        return redirect(url_for('posts_list'))
    
    if post.user_id != current_user.id:
        flash('Это не твоё объявление, брат', 'error')
        return redirect(url_for('posts_list'))
    
    db.session.delete(post)
    db.session.commit()
    flash('Объявление удалено', 'success')
    
    next_url = request.form.get('next') or request.referrer or url_for('posts_list')
    return redirect(next_url)


# ==================== INIT DB + SEED ====================

def seed_data():
    if User.query.count() > 0:
        return
    
    demo_users = [
        {'username': 'ace_killer', 'display_name': 'AceKiller', 'rank': 'Ace', 'kd': 4.2, 'winrate': 28.5, 'avg_damage': 620, 'modes': 'Squad,Ranked', 'language': 'Русский', 'has_mic': True, 'region': 'EU', 'bio': 'Ищу адекватных в ранк. Без токсиков.', 'discord': 'acekiller#1234', 'rep': 15},
        {'username': 'sniper_pro', 'display_name': 'SniperGod', 'rank': 'Conqueror', 'kd': 5.8, 'winrate': 35.0, 'avg_damage': 780, 'modes': 'Squad,FPP', 'language': 'Русский', 'has_mic': True, 'region': 'EU', 'bio': 'Конк, ищу тим на пуш. Микро обязательно.', 'discord': 'snipergod', 'rep': 42},
        {'username': 'noob_but_try', 'display_name': 'TryingHard', 'rank': 'Gold', 'kd': 1.8, 'winrate': 12.0, 'avg_damage': 280, 'modes': 'Duo,Squad', 'language': 'Русский', 'has_mic': False, 'region': 'EU', 'bio': 'Учусь, не кидайте сразу.', 'telegram': '@tryinghard', 'rep': 3},
        {'username': 'toxic_queen', 'display_name': 'ToxicQueen', 'rank': 'Crown', 'kd': 3.1, 'winrate': 22.0, 'avg_damage': 510, 'modes': 'Squad,TPP', 'language': 'English', 'has_mic': True, 'region': 'NA', 'bio': 'I will flame you. Join if you can handle.', 'discord': 'toxicqueen', 'rep': 8},
        {'username': 'chill_player', 'display_name': 'ChillGuy', 'rank': 'Platinum', 'kd': 2.4, 'winrate': 18.5, 'avg_damage': 390, 'modes': 'Duo,Squad', 'language': 'Русский', 'has_mic': True, 'region': 'EU', 'bio': 'Просто играю в кайф. Без стресса.', 'telegram': '@chillguy', 'rep': 21},
        {'username': 'drop_hot', 'display_name': 'HotDropper', 'rank': 'Diamond', 'kd': 3.9, 'winrate': 25.0, 'avg_damage': 550, 'modes': 'Squad,Ranked', 'language': 'Русский', 'has_mic': True, 'region': 'AS', 'bio': 'Люблю горячие дропы. Pochinki only.', 'discord': 'hotdrop', 'rep': 11},
        {'username': 'support_main', 'display_name': 'SupportMain', 'rank': 'Ace', 'kd': 2.9, 'winrate': 31.0, 'avg_damage': 420, 'modes': 'Squad,Ranked', 'language': 'Русский', 'has_mic': True, 'region': 'EU', 'bio': 'Играю саппортом, кидаю гранаты, реву. Ищу киллеров.', 'discord': 'supportmain', 'rep': 27},
        {'username': 'solo_king', 'display_name': 'SoloKing', 'rank': 'Conqueror', 'kd': 6.5, 'winrate': 40.0, 'avg_damage': 890, 'modes': 'Solo,FPP', 'language': 'English', 'has_mic': False, 'region': 'NA', 'bio': 'Solo only. Don\'t ask for team.', 'rep': 5},
    ]
    
    for u in demo_users:
        user = User(
            username=u['username'],
            display_name=u['display_name'],
            rank=u['rank'],
            kd=u['kd'],
            winrate=u['winrate'],
            avg_damage=u['avg_damage'],
            preferred_modes=u['modes'],
            language=u['language'],
            has_mic=u['has_mic'],
            region=u['region'],
            bio=u['bio'],
            discord=u.get('discord', ''),
            telegram=u.get('telegram', ''),
            reputation=u['rep'],
            looking_for_team=True,
            last_seen=datetime.utcnow() - timedelta(minutes=5)
        )
        user.set_password('demo123')
        db.session.add(user)
    
    db.session.commit()
    
    # Пара постов
    users = User.query.all()
    posts_data = [
        (users[0], 'Ищу 2-3 адекватных в ранк Ace+', 'Без токсиков, с микро, играем вечером по МСК. Цель — конк.'),
        (users[1], 'Конк ищет тим на пуш', 'FPP Squad. Нужны люди с руками и головой. Discord обязателен.'),
        (users[4], 'Дуо на чилл', 'Просто погонять, посмеяться. Ранг не важен.'),
        (users[6], 'Саппорт ищет киллеров', 'Я кидаю всё, вы фраги делаете. Ранк Ace+.'),
    ]
    
    for user, title, desc in posts_data:
        post = TeamPost(user_id=user.id, title=title, description=desc, mode='Squad', rank_needed='Ace')
        db.session.add(post)
    
    db.session.commit()
    print('✅ Seed data loaded')


def _migrate_columns():
    """Добавляет новые колонки в sqlite, если база уже была."""
    stmts = [
        'ALTER TABLE user ADD COLUMN email VARCHAR(120) DEFAULT ""',
        'ALTER TABLE user ADD COLUMN reset_token VARCHAR(64) DEFAULT ""',
        'ALTER TABLE user ADD COLUMN reset_token_expires DATETIME',
    ]
    with db.engine.connect() as conn:
        for s in stmts:
            try:
                conn.execute(db.text(s))
                conn.commit()
            except Exception:
                conn.rollback()


with app.app_context():
    db.create_all()
    _migrate_columns()
    seed_data()


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '1') == '1'
    print('=' * 50)
    print('PUBG Teammates Finder')
    print(f'Запуск: http://127.0.0.1:{port}')
    print('Демо-логины: ace_killer / demo123  (и другие)')
    print('=' * 50)
    app.run(host='0.0.0.0', port=port, debug=debug)
