from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from backend.model.make_submission import DEFAULT_LANGUAGE, SUFFIX_MAP
from backend.models import db

settings = Blueprint('settings', __name__, template_folder='../../frontend/templates')


@settings.route('/settings', methods=['GET', 'POST'])
@login_required
def show():
    if request.method == 'POST':
        language = request.form.get('default_language')
        if language not in SUFFIX_MAP:
            flash('Unknown language.', 'error')
        else:
            current_user.default_language = language
            db.session.commit()
            flash('Settings saved.', 'success')
        return redirect(url_for('settings.show'))
    return render_template('settings.html')


@settings.app_context_processor
def languages():
    """For the language menu of every submit form."""
    return {'languages': SUFFIX_MAP,
            'default_language': getattr(current_user, 'default_language', None) or DEFAULT_LANGUAGE}
