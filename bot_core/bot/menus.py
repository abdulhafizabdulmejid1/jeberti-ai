"""
JEBERTI AI — Clean Main User Keyboard & Admin Inline Dashboard Menus
Normal free-text conversation ALWAYS works without pressing any button first.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

BTN_CHAT = "Chat with JEBERTI AI"
BTN_STUDENTS = "Student Profiles"
BTN_PAYMENT = "My Payment"
BTN_SCHOOL = "School Information"
BTN_FAREWELL = "Farewell Information"
BTN_ANNOUNCEMENTS = "Announcements"
BTN_ABOUT = "About JEBERTI AI"

MAIN_MENU_BUTTONS = {
    BTN_CHAT,
    BTN_STUDENTS,
    BTN_PAYMENT,
    BTN_SCHOOL,
    BTN_FAREWELL,
    BTN_ANNOUNCEMENTS,
    BTN_ABOUT,
}


def build_main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_CHAT), KeyboardButton(text=BTN_PAYMENT)],
            [KeyboardButton(text=BTN_STUDENTS), KeyboardButton(text=BTN_SCHOOL)],
            [KeyboardButton(text=BTN_FAREWELL), KeyboardButton(text=BTN_ANNOUNCEMENTS)],
            [KeyboardButton(text=BTN_ABOUT)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Type a message in Amharic or English...",
    )


def build_admin_inline_keyboard(mode: str = "admin") -> InlineKeyboardMarkup:
    toggle_lbl = "Switch to User Mode" if mode == "admin" else "Switch to Admin Mode"
    toggle_cb = "adm:mode:user" if mode == "admin" else "adm:mode:admin"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Overview", callback_data="adm:overview"),
                InlineKeyboardButton(text="User Stats", callback_data="adm:ustats"),
            ],
            [
                InlineKeyboardButton(text="Users", callback_data="adm:users:1"),
                InlineKeyboardButton(text="Groups", callback_data="adm:groups"),
            ],
            [
                InlineKeyboardButton(text="Broadcast History", callback_data="adm:bchist"),
                InlineKeyboardButton(text="Failed Deliveries", callback_data="adm:bcfail"),
            ],
            [
                InlineKeyboardButton(text="Sync Sheets", callback_data="adm:sync"),
                InlineKeyboardButton(text="Backup DB", callback_data="adm:backup"),
            ],
            [
                InlineKeyboardButton(text="Audit & Errors", callback_data="adm:logs"),
                InlineKeyboardButton(text="Pending Review", callback_data="adm:pending"),
            ],
            [
                InlineKeyboardButton(text="Direct DM / Personal", callback_data="adm:dm"),
                InlineKeyboardButton(text="Roast Words", callback_data="adm:roast"),
            ],
            [
                InlineKeyboardButton(text=toggle_lbl, callback_data=toggle_cb),
            ],
        ]
    )
