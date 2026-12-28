"""Offline tests for the WhatsApp first-available reservation engine."""
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from abenext_merchant.support import twilio_whatsapp_store as p
from abenext_merchant.support import twilio_whatsapp_slots as slots

C={"account_sid":"AC"+"a"*32,"business_number":"+12125550123"}
AGENTS=["a@example.invalid","b@example.invalid","c@example.invalid","d@example.invalid"]

def sid(n):
    return "CA"+format(n,"032x")

def reserve(db,n,agents=AGENTS,c=C):
    return slots.reserve(db,c,"M"+str(n),"+12125550124",sid(n),100,agents)

class WhatsAppSlotsTest(unittest.TestCase):
    def test_capacity_and_release(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertEqual([reserve(db,n) for n in (1,2,3)],AGENTS[:3])
            self.assertIsNone(reserve(db,4))
            self.assertEqual(slots.owner(db,C,sid(4))[3],"busy")
            self.assertTrue(p.complete_call(db,C,sid(2),"completed",12))
            self.assertEqual(reserve(db,5),AGENTS[1])

    def test_replay_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertEqual(reserve(db,1),AGENTS[0])
            self.assertIsNone(reserve(db,1,AGENTS[1:]))
            self.assertEqual(slots.owner(db,C,sid(1)),(AGENTS[0],"M1","+12125550124","initiated"))

    def test_busy_agent_and_empty_candidates(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertEqual(reserve(db,1,[AGENTS[0]]),AGENTS[0])
            self.assertIsNone(reserve(db,2,[AGENTS[0]]))
            self.assertIsNone(reserve(db,3,[]))
            self.assertEqual(reserve(db,4,[AGENTS[1]]),AGENTS[1])

    def test_scope_isolation(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertEqual(reserve(db,1),AGENTS[0])
            other=dict(C,account_sid="AC"+"b"*32)
            self.assertIsNone(slots.owner(db,other,sid(1)))
            self.assertEqual(reserve(db,1,c=other),AGENTS[0])

    def test_parallel_reservations(self):
        with tempfile.TemporaryDirectory() as tmp:
            private=Path(tmp)
            with p.store(private):
                pass
            barrier=threading.Barrier(4)
            def attempt(n):
                with p.store(private) as db:
                    barrier.wait(timeout=10)
                    return reserve(db,n)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results=list(pool.map(attempt,range(1,5)))
            accepted=[u for u in results if u is not None]
            self.assertEqual(len(accepted),3)
            self.assertEqual(len(set(accepted)),3)
            with p.store(private) as db:
                states=db.execute("SELECT state FROM calls WHERE scope=?",(p.scope(C),)).fetchall()
                self.assertEqual(states.count(("initiated",)),3)
                self.assertEqual(states.count(("busy",)),1)

if __name__=="__main__":
    unittest.main()
