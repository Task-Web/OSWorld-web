import asyncio
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from app.contact_model import ContactReplies, visible_history
from app.state_store import StateStore


def message(id, sender, text, thread=None):
    return dict(
        messageId=id, senderId=sender, content=text, threadId=thread, attachments=[]
    )


class ContactModelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service = ContactReplies(
            "lee-world",
            {p: "Private role for " + p for p in ["casey", "jo", "sam", "lee"]},
            {},
        )
        self.service.complete = AsyncMock(return_value="That works for me.")
        self.store = StateStore()
        self.tc = dict(
            currentUser={"userId": "lee"},
            users=[dict(userId=p, fullName=p) for p in ["lee", "casey", "jo", "sam"]],
            channels=[
                dict(channelId="group", members=["lee", "casey", "jo", "sam"]),
                dict(channelId="subgroup", members=["lee", "casey"]),
            ],
            dms=[
                dict(dmId="dm_casey", participants=["lee", "casey"]),
                dict(dmId="dm_jo", participants=["lee", "jo"]),
            ],
            threads={"thread1": dict(replies=[])},
            messages={
                "group": [message("g1", "lee", "Anyone interested?")],
                "subgroup": [message("sub1", "casey", "Subgroup context")],
                "dm_casey": [message("c1", "casey", "I approved 214 D at $335.")],
                "dm_jo": [message("j1", "jo", "PRIVATE_JO_REASON")],
            },
        )
        await self.store.replace_state("lee-world", dict(data={"teamchat": self.tc}))

    async def asyncTearDown(self):
        for task in self.service.tasks:
            task.cancel()
        if self.service.tasks:
            await asyncio.gather(*self.service.tasks, return_exceptions=True)

    async def add(self, conv, row):
        def update(state):
            state.data["teamchat"]["messages"][conv].append(row)
            return True

        await self.store.update_state("lee-world", update)

    async def finish(self):
        await asyncio.gather(*list(self.service.tasks))
        return (await self.store.get_state("lee-world")).data["teamchat"]

    def test_visibility_includes_shared_history_excludes_other_dms(self):
        context = visible_history(
            self.tc, "casey", "group", self.tc["messages"]["group"][0]
        )
        self.assertEqual(set(context), {"group", "subgroup", "dm_casey"})
        self.assertNotIn("PRIVATE_JO_REASON", json.dumps(context))

    async def test_dm_replies_as_friend_and_retains_prior_approval(self):
        row = message("c2", "lee", "Still happy with that price?")
        await self.add("dm_casey", row)
        self.assertTrue(
            await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        )
        tc = await self.finish()
        self.assertEqual(tc["messages"]["dm_casey"][-1]["senderId"], "casey")
        args = self.service.complete.call_args.args
        self.assertIn("I approved 214 D at $335", json.dumps(args[1]))
        self.assertNotIn("PRIVATE_JO_REASON", json.dumps(args))
        self.assertEqual(tc["messages"]["dm_casey"][-2]["replyStatus"], "replied")

    async def test_group_has_independent_voices_no_simulated_lee(self):
        async def answer(actor, *args):
            return None if actor == "sam" else "Reply from " + actor

        self.service.complete.side_effect = answer
        row = self.tc["messages"]["group"][0]
        await self.service.enqueue(self.store, "lee-world", "group", "channel", row)
        tc = await self.finish()
        self.assertEqual(
            {r["senderId"] for r in tc["messages"]["group"][1:]}, {"casey", "jo"}
        )
        self.assertNotIn(
            "lee", [c.args[0] for c in self.service.complete.call_args_list]
        )

    async def test_thread_replies_and_duplicate_delivery(self):
        row = message("c2", "lee", "Can you confirm?", thread="thread1")
        await self.add("dm_casey", row)
        await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        await self.finish()
        await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        tc = await self.finish()
        replies = [r for r in tc["messages"]["dm_casey"] if r.get("replyTo") == "c2"]
        self.assertEqual(len(replies), 1)
        self.assertEqual(tc["threads"]["thread1"]["replies"], [replies[0]["messageId"]])

    async def test_unconfigured_identity_does_not_get_personas(self):
        self.assertFalse(
            await self.service.enqueue(
                self.store,
                "other-world",
                "group",
                "channel",
                self.tc["messages"]["group"][0],
            )
        )
        self.service.complete.assert_not_called()

    async def test_model_failure_is_visible_not_fabricated(self):
        self.service.complete.side_effect = TimeoutError()
        row = message("c2", "lee", "Hello")
        await self.add("dm_casey", row)
        await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        tc = await self.finish()
        self.assertEqual(tc["messages"]["dm_casey"][-1]["replyStatus"], "failed")
        self.assertEqual(len(tc["messages"]["dm_casey"]), 2)

    def test_later_questions_are_not_mixed_into_earlier_turn(self):
        outgoing = self.tc["messages"]["group"][0]
        self.tc["messages"]["group"].append(message("g2", "lee", "FUTURE_QUESTION"))
        context = visible_history(self.tc, "casey", "group", outgoing)
        self.assertNotIn("FUTURE_QUESTION", json.dumps(context))

    async def test_removed_member_cannot_deliver(self):
        async def answer(*args):
            def update(state):
                state.data["teamchat"]["dms"][0]["participants"] = ["lee"]
                return True

            await self.store.update_state("lee-world", update)
            return "I should not be delivered"

        self.service.complete.side_effect = answer
        row = message("c2", "lee", "Hello")
        await self.add("dm_casey", row)
        await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        tc = await self.finish()
        self.assertEqual(len(tc["messages"]["dm_casey"]), 2)

    async def test_fictional_clock_keeps_new_question_and_reply_in_history_year(self):
        self.service.clock_offset = (
            datetime(2028, 11, 4, 16, tzinfo=timezone.utc) - datetime.now(timezone.utc)
        ).total_seconds()
        row = message("c2", "lee", "Are we still going?")
        await self.add("dm_casey", row)
        await self.service.enqueue(self.store, "lee-world", "dm_casey", "dm", row)
        tc = await self.finish()
        for item in tc["messages"]["dm_casey"][-2:]:
            self.assertEqual(datetime.fromisoformat(item["timestamp"]).year, 2028)


if __name__ == "__main__":
    unittest.main()
