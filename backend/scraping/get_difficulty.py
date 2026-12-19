from bs4 import BeautifulSoup
import json
import requests
import re

BASE = "https://open.kattis.com/problems"

def get_difficulty(shortname: str):
    """``(difficulty, breakpoints)`` of a problem, or None for a bad shortname.

    The difficulty can be a single value ("3.4") or a range ("1.7 - 1.9"), in
    which case it is the max. A range means that the points depend on the score;
    breakpoints is then ``[[score, difficulty], ...]``, and otherwise None.
    """
    try:
        url = f"{BASE}/{shortname}"
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')

        diff_element = soup.find('span', class_='difficulty_number')
        numbers = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', diff_element.text)]
        if not numbers:
            return None
    except requests.RequestException as e:
        print(f"Error fetching URL {url}: {e}")
        return None
    if len(numbers) == 1:
        return numbers[0], None
    return max(numbers), get_breakpoints(shortname) or [[0, min(numbers)], [100, max(numbers)]]


def get_breakpoints(shortname: str):
    """``[[score, difficulty], ...]`` from the graph on the statistics page, or
    None if it can't be read. Kattis leaves the graph out when there are only two
    breakpoints."""
    try:
        response = requests.get(f"{BASE}/{shortname}/statistics", timeout=20)
        response.raise_for_status()
        graph = BeautifulSoup(response.text, 'html.parser').find(id='difficulty-line')
        if graph is None:
            return None
        return sorted([b['breakpoint'], b['difficulty']] for b in json.loads(graph['data-breakpoints']))
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        print(f"No breakpoints for {shortname}: {e!r}")
        return None


if __name__ == "__main__":
    for shortname in ["includefile", "snoproblem"]:
        print(shortname, get_difficulty(shortname))
