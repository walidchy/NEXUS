"""The windows of other programs, for a model that has a task to do in them.

The tools in `desktop.py` carry out what the user says click by click. These are for “open Notepad, write a shopping list
and save it”, where a model has to find the way: it reads the window, does one thing, and reads it again.

* `tools.py` has the four tools.
* `work.py` is what one task knows of the window it is at work in.
* `view.py` turns a window into a short list with numbers.
* `ahead.py` says what can come next.
* `limits.py` names what is not done this way, whatever the user answers.
* `texts.py` and `files.py` are about what is typed there, and where a file goes that a program saves.
* `beside.py` is how a small model reads the request and what comes back: that these tools are meant, and which call is next.
* `document.py` finds the text of the user that is meant, when it is not the one in the window.
"""

from nexus.tools.window.tools import TOOLS
from nexus.tools.window.work import MOST

__all__ = ["MOST", "TOOLS"]
