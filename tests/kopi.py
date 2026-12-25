"""Stands in for Claude on the recording fixtures/kopi.mp4.

The answers are what a careful person would say about each frame, with the
widgets where the demo app really draws them. They go through the same parsing
as real answers.
"""

from __future__ import annotations

from typing import Any


def widget(element_id: str, role: str, text: str | None, box: tuple[int, int, int, int], dynamic: bool = False) -> dict:
    return {
        "element_id": element_id,
        "role": role,
        "visible_text": text,
        "description": f"{text or element_id} in the demo app",
        "dynamic_content": dynamic,
        "box": dict(zip(("x0", "y0", "x1", "y1"), box)),
    }


def screen(name: str, *widgets: dict, overlay: str | None = None) -> dict:
    return {"screen": name, "screen_description": f"The {name} page", "url": None, "overlay": overlay, "widgets": [*widgets]}


CART_LINK = widget("lnk_cart", "link", "Cart 0", (1183, 14, 1240, 38), dynamic=True)
DISCOVERED = [
    screen(
        "login",
        widget("hdr_sign_in", "heading", "Sign in", (214, 105, 1066, 153)),
        widget("txt_email", "textbox", "Email", (235, 238, 613, 284)),
        widget("txt_password", "textbox", "Password", (235, 326, 613, 372)),
        widget("chk_remember", "checkbox", "Remember me", (239, 391, 252, 404)),
        widget("btn_sign_in", "button", "Sign in", (235, 426, 328, 470)),
    ),
    screen(
        "products",
        CART_LINK,
        widget("hdr_beans", "heading", "Beans", (214, 105, 1066, 153)),
        *(
            widget(f"btn_add_{name}", "button", "Add to cart", (920, 198 + 106 * i, 1045, 242 + 106 * i))
            for i, name in enumerate(("gayo", "toraja", "kintamani", "flores", "java", "mandheling"))
        ),
    ),
    screen("products", CART_LINK, widget("btn_add_papua", "button", "Add to cart", (920, 319, 1045, 363))),
    screen("products", widget("lbl_added", "text", "Papua added", (1113, 716, 1248, 768)), overlay="toast_added"),
    screen(
        "cart",
        widget("hdr_cart", "heading", "Cart", (214, 105, 1066, 153)),
        widget("lbl_total", "text", "Rp150.000", (960, 278, 1045, 302), dynamic=True),
        widget("btn_checkout", "button", "Checkout", (214, 339, 327, 383)),
    ),
    screen(
        "cart",
        widget("hdr_place_order", "heading", "Place this order?", (547, 352, 733, 388)),
        widget("btn_confirm_order", "button", "Place order", (547, 408, 673, 452)),
        overlay="modal_confirm_order",
    ),
    screen("done", widget("lbl_success", "text", "Order placed. Thank you!", (214, 84, 1066, 144))),
]


def seen(name: str, overlay: str = "none") -> dict:
    return {"screen": name, "overlay": overlay, "confidence": 0.95}


CLASSIFIED = [
    *[seen("login")] * 6, seen("UNKNOWN"), seen("products"), seen("products", "NEW"),
    seen("UNKNOWN"), seen("cart", "NEW"), seen("UNKNOWN"),
]  # fmt: skip


def did(action: str, element_id: str | None, at: tuple[int, int], *, text: str | None = None, confidence: float = 0.95, **more) -> dict:
    return {
        "action": action,
        "element_id": element_id,
        "alternatives": [],
        "x": at[0],
        "y": at[1],
        "typed_text": text,
        "masked": False,
        "role": "button",
        "visible_text": None,
        "confidence": confidence,
        "reasoning": f"{element_id or 'Nothing'} reacts between the frames.",
        **more,
    }


GROUNDED = [
    did("tap", "txt_email", (424, 261)),
    did("type", "txt_email", (424, 261), text="budi@example.com"),
    did("tap", "txt_password", (424, 349)),
    did("type", "txt_password", (424, 349), masked=True),
    did("tap", "chk_remember", (245, 397)),
    did("tap", "btn_sign_in", (281, 448)),
    did("none", None, (0, 0)),  # the page that loads 0.9 s after the tap
    did("tap", "btn_add_papua", (982, 341)),
    did("tap", "lnk_cart", (1211, 26)),
    did("tap", "btn_checkout", (270, 361)),
    did("tap", "btn_confirm_order", (610, 430)),
]


def check(kind: str, element_id: str | None, expected: str | None = None) -> dict:
    return {"checks": [{"type": kind, "element_id": element_id, "expected": expected}], "question": None, "candidates": []}


class Kopi:
    """Answers in the order the pipeline asks. `checks` maps a sentence to its answer."""

    def __init__(self, checks: dict[str, Any] | None = None, grounded: list[dict] = GROUNDED):
        self.scripts = {"You recognize": list(CLASSIFIED), "You list": list(DISCOVERED), "You read": list(grounded)}
        self.checks = checks or {}

    def __call__(self, question: dict) -> Any:
        for opening, answers in self.scripts.items():
            if question["system"].startswith(opening):
                return answers.pop(0)
        sentence = question["content"][-1]["text"].partition("Sentence: ")[2]
        return self.checks[sentence]
