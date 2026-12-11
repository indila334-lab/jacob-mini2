#!/usr/bin/env python3
"""Offline SHA rotation fixture built from real-owner escaped Bash lines."""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,here/path)
 mod=importlib.util.module_from_spec(spec)
 spec.loader.exec_module(mod)
 return mod

current=load("prior_phone", "test_phone_remote_go_receipt.py")
prior=load("prior_patch", "patch_phone_remote_go_receipt.py")
patcher=load("next_patch","patch_phone_new_go_digest.py")
OLD=prior.NEW
NEW="87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a"
PHONE=prior.patch_bytes(current.BASE)  # equivalent to user success in GOPHONE_V2

class NextPhonePin(unittest.TestCase):
 def test_original_real_owner_quote_and_current_pin(self):
  self.assertIn((patcher.PREFIX+OLD+patcher.SUFFIX).encode(),PHONE)
  self.assertIn(b"check_remote_diag(){",PHONE)
 def test_exact_bytewise_sole_remote_hash_rotation(self):
  out=patcher.patch(PHONE,OLD,NEW)
  self.assertEqual(out.replace(NEW.encode(),OLD.encode(),1),PHONE)
  self.assertEqual(len(out),len(PHONE))
 def test_preserve_phone_payload_and_original_r4_verification(self):
  out=patcher.patch(PHONE,OLD,NEW)
  for marker in (b'[ "$(shasum "$go_file")" = "$go_sha" ]',
    b'old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5',
    b"fail remote_diag_integrity",
    b'--verify',b'--live'):
   self.assertEqual(PHONE.count(marker),out.count(marker))
 def test_reject_mismatch_with_phone_current_sha(self):
  with self.assertRaises(ValueError):
   patcher.patch(PHONE,"e"*64,NEW)
 def test_reject_double_patch(self):
  after=patcher.patch(PHONE,OLD,NEW)
  with self.assertRaises(ValueError):patcher.patch(after,OLD,NEW)
 def test_reject_multiple_matches(self):
  token=(patcher.PREFIX+OLD+patcher.SUFFIX).encode()
  with self.assertRaises(ValueError):patcher.patch(PHONE.replace(token,token+b"\n"+token),OLD,NEW)
 def test_refuse_missing_old_guard(self):
  with self.assertRaises(ValueError):patcher.patch(PHONE.replace(b'old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5',b'old_go_sha=unknown'),OLD,NEW)
 def test_new_phone_is_valid_bash(self):
  out=patcher.patch(PHONE,OLD,NEW)
  cp=subprocess.run(["bash","-n"],input=out,capture_output=True)
  self.assertEqual(cp.returncode,0,cp.stderr)
 def test_non_ascii_prompts_survive_exactly(self):
  withtext=PHONE+b'# \xd0\x92\xd0\xa2\xd0\x9e\xd0\xa0\xd0\x9e\xd0\x99 \xd0\x92\xd0\x9e\xd0\x9f\xd0\xa0\xd0\x9e\xd0\xa1\n'
  out=patcher.patch(withtext,OLD,NEW)
  self.assertEqual(out.replace(NEW.encode(),OLD.encode(),1),withtext)

if __name__=="__main__":
 unittest.main()
