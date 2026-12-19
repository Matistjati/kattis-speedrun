import time

from flask import Blueprint, url_for, render_template, redirect, request, flash
from flask_login import LoginManager, login_user
from werkzeug.security import check_password_hash, generate_password_hash

from backend.models import db, User

login = Blueprint('login', __name__, template_folder='../../frontend/templates')
login_manager = LoginManager()
login_manager.init_app(login)

MIN_PIN_LENGTH = 4
MAX_WRONG_PINS = 5   # per name and address, within a minute
_wrong_pins = {}     # (address, username) -> times


def _recent_wrong_pins(key):
    recent = [t for t in _wrong_pins.get(key, []) if time.time() - t < 60]
    if recent:
        _wrong_pins[key] = recent
    else:
        _wrong_pins.pop(key, None)
    return recent


@login.route('/login', methods=['GET', 'POST'])
def show():
    if request.method == 'GET':
        return render_template('login.html')

    username = request.form.get('username', '').strip()
    pin = request.form.get('pin', '')

    def refuse(message):
        flash(message, 'error')
        return redirect(url_for('login.show'))

    if not username or len(username) > 64:
        return refuse('Please enter a username (at most 64 characters).')

    user = User.query.filter_by(username=username).first()
    if user and user.pin_hash:
        # nginx sets X-Real-IP; the app itself only ever sees localhost.
        key = (request.headers.get('X-Real-IP', request.remote_addr), username)
        if len(_recent_wrong_pins(key)) >= MAX_WRONG_PINS:
            return refuse('Too many wrong PINs. Wait a minute and try again.')
        if not check_password_hash(user.pin_hash, pin):
            _wrong_pins.setdefault(key, []).append(time.time())
            return refuse('Wrong PIN for that username.')
    else:
        # First login with the name: whoever it is picks the PIN.
        if len(pin) < MIN_PIN_LENGTH:
            return refuse(f'Pick a PIN of at least {MIN_PIN_LENGTH} characters.')
        if not user:
            user = User(username=username)
            db.session.add(user)
        user.pin_hash = generate_password_hash(pin)
        db.session.commit()

    login_user(user)
    return redirect(url_for('submission_queue.show'))
