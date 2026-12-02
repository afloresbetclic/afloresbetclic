"""Handle interactive Tic-Tac-Toe moves triggered via GitHub Issues."""

import json
import os
from pathlib import Path
import re
import urllib.request

README_PATH = Path("README.md")
STATE_PATH = Path(".github/game/tictactoe.json")
START_MARKER = "<!-- GAME:START -->"
END_MARKER = "<!-- GAME:END -->"
WIN_LINES = [
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
]


def check_winner(board: list[str]) -> str | None:
    for a, b, c in WIN_LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    if all(cell != "" for cell in board):
        return "DRAW"
    return None


def pick_bot_move(board: list[str]) -> int | None:
    empty = [i for i, cell in enumerate(board) if cell == ""]
    if not empty:
        return None
    for player in ("O", "X"):
        for idx in empty:
            probe = board[:]
            probe[idx] = player
            if check_winner(probe) == player:
                return idx
    for preferred in (4, 0, 2, 6, 8):
        if preferred in empty:
            return preferred
    return empty[0]


def render_board(repo: str, state: dict, status_line: str) -> str:
    board = state["board"]
    finished = check_winner(board) is not None

    def cell_md(idx: int) -> str:
        val = board[idx]
        if val == "X":
            return "❌"
        if val == "O":
            return "⭕"
        if finished:
            return "⬜"
        pos = idx + 1
        url = f"https://github.com/{repo}/issues/new?title=tictactoe%3Amove%3A{pos}&body=Click+%22Create%22+to+play+square+{pos}!"
        return f"[⬜]({url})"

    rows = [
        f"| {cell_md(r)} | {cell_md(r + 1)} | {cell_md(r + 2)} |"
        for r in (0, 3, 6)
    ]
    scoreboard = (
        f"**Scoreboard:** Visitors `{state['visitors']}` — Bot `{state['bot']}` — Draws `{state['draws']}`"
    )
    reset_link = (
        f" · [🔄 Start New Game](https://github.com/{repo}/issues/new?title=tictactoe%3Areset&body=Click+%22Create%22+to+start+a+new+game!)"
        if finished
        else ""
    )

    return "\n".join([
        START_MARKER,
        "| | | |",
        "| :---: | :---: | :---: |",
        *rows,
        "",
        f"{status_line} · {scoreboard}{reset_link}",
        END_MARKER,
    ])


def close_issue(repo: str, issue_number: int, token: str, comment: str) -> None:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }
    for path, method, payload in (
        (f"issues/{issue_number}/comments", "POST", {"body": comment}),
        (f"issues/{issue_number}", "PATCH", {"state": "closed"}),
    ):
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method=method,
        )
        urllib.request.urlopen(req, timeout=15).close()


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]

    issue = event["issue"]
    title = issue["title"].strip()
    user = issue["user"]["login"]
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    board = state["board"]

    if title == "tictactoe:reset":
        state["board"] = [""] * 9
        state["last_player"] = ""
        status = f"**Status:** New game started by @{user}! Your turn (`❌`)"
        reply = f"New game started! Thanks for playing, @{user}."
    elif title.startswith("tictactoe:move:"):
        try:
            pos = int(title.split(":")[-1]) - 1
        except ValueError:
            pos = -1

        if pos < 0 or pos > 8 or board[pos] != "" or check_winner(board) is not None:
            close_issue(repo, issue["number"], token, "That square is unavailable or the game already ended. Check the board on the profile README!")
            return

        board[pos] = "X"
        state["last_player"] = user
        outcome = check_winner(board)

        if outcome == "X":
            state["visitors"] += 1
            status = f"**Status:** 🎉 @{user} (`❌`) won!"
            reply = f"Nice move! You (`❌`) won the game, @{user}!"
        elif outcome == "DRAW":
            state["draws"] += 1
            status = "**Status:** 🤝 Draw game!"
            reply = f"Good match, @{user} — it's a draw!"
        else:
            bot_pos = pick_bot_move(board)
            if bot_pos is not None:
                board[bot_pos] = "O"
            outcome = check_winner(board)
            if outcome == "O":
                state["bot"] += 1
                status = f"**Status:** 🤖 Bot (`⭕`) won against @{user}!"
                reply = f"Bot (`⭕`) played square {bot_pos + 1} and won! Better luck next round, @{user}."
            elif outcome == "DRAW":
                state["draws"] += 1
                status = "**Status:** 🤝 Draw game!"
                reply = f"Bot (`⭕`) played square {bot_pos + 1} — it's a draw, @{user}!"
            else:
                status = f"**Status:** Last move by @{user} · Your turn (`❌`)"
                reply = f"Move recorded on square {pos + 1}! Bot replied on square {bot_pos + 1}."
    else:
        return

    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    readme = README_PATH.read_text(encoding="utf-8")
    section = render_board(repo, state, status)
    pattern = re.compile(rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}", re.DOTALL)
    updated, count = pattern.subn(section, readme, count=1)
    if count != 1:
        raise RuntimeError("Could not find GAME markers in README.md")
    README_PATH.write_text(updated, encoding="utf-8")
    close_issue(repo, issue["number"], token, reply)


if __name__ == "__main__":
    main()
