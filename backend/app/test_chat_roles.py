import unittest
from typing import get_args

from pydantic import ValidationError

from app.chat_roles import ChatRole, ROLE_CRITERIA, role_instruction
from app.schemas import ChatCreate, GeneralChatCreate


class ChatRoleTests(unittest.TestCase):
    def test_every_selectable_role_has_distinct_server_criteria(self) -> None:
        roles = get_args(ChatRole)
        self.assertEqual(set(roles), set(ROLE_CRITERIA))
        self.assertEqual(len(roles), len(set(ROLE_CRITERIA.values())))
        for role in roles:
            prompt = role_instruction(role)
            self.assertIn(role, prompt)
            self.assertIn(ROLE_CRITERIA[role], prompt)
            self.assertIn("does not grant permissions", prompt)

    def test_general_chat_requires_a_valid_role(self) -> None:
        payload = {"content": "Review this", "view": "dashboard"}
        with self.assertRaises(ValidationError):
            GeneralChatCreate.model_validate(payload)
        with self.assertRaises(ValidationError):
            GeneralChatCreate.model_validate({**payload, "chat_role": "superuser"})
        self.assertEqual(GeneralChatCreate.model_validate({**payload, "chat_role": "QA Lead"}).chat_role, "QA Lead")

    def test_ri_chat_accepts_a_selected_role(self) -> None:
        self.assertEqual(ChatCreate(content="Review this", chat_role="SDET").chat_role, "SDET")
        self.assertEqual(ChatCreate(content="Review this").chat_role, "BA / PO")
        with self.assertRaises(ValidationError):
            ChatCreate(content="Review this", chat_role="superuser")


if __name__ == "__main__":
    unittest.main()
