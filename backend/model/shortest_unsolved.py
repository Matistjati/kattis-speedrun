from flask import Blueprint, render_template

from backend.model.problems import problem_list, team_status
from backend.models import current_speedrun

shortest_unsolved = Blueprint('shortest_unsolved', __name__, template_folder='../../frontend/templates')


@shortest_unsolved.route('/shortest-unsolved', methods=['GET'])
def show():
    """Filtered and sorted in the browser, see shortest_unsolved.js."""
    return render_template('shortest_unsolved.html', status=team_status(current_speedrun()), version=problem_list()[1])
