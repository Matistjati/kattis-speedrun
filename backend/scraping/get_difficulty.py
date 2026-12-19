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
    return max(numbers), get_breakpoints(shortname, min(numbers), max(numbers))


def get_breakpoints(shortname: str, lowest: float, highest: float):
    """``[[score, difficulty], ...]`` from the graph on the statistics page.

    Kattis leaves the graph out when there are only two breakpoints. The second one
    is then taken to be the best score anyone got: not every problem is scored out
    of 100."""
    for attempt in range(2):
        try:
            response = requests.get(f"{BASE}/{shortname}/statistics", timeout=20)
            response.raise_for_status()
            page = BeautifulSoup(response.text, 'html.parser')
            graph = page.find(id='difficulty-line')
            if graph is not None:
                return sorted([b['breakpoint'], b['difficulty']] for b in json.loads(graph['data-breakpoints']))
            return [[0, lowest], [best_score(page) or 100, highest]]
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            print(f"No breakpoints for {shortname}: {e!r}")
    return [[0, lowest], [100, highest]]


def best_score(statistics_page):
    """The highest score in the lists of best submissions, or None."""
    scores = []
    for table in statistics_page.find_all('table'):
        header = [cell.get_text(strip=True) for cell in table.find_all('th')]
        if 'Score' not in header:
            continue
        for row in table.find_all('tr'):
            cells = row.find_all('td')
            if len(cells) == len(header):
                score = re.match(r'\d+(\.\d+)?', cells[header.index('Score')].get_text(strip=True))
                if score:
                    scores.append(float(score.group()))
    return max(scores, default=None)


if __name__ == "__main__":
    for shortname in ["includefile", "snoproblem"]:
        print(shortname, get_difficulty(shortname))
