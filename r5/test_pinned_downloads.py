#!/usr/bin/env python3
"""CI-only actual HTTP fetch test: exactly what Termux stage downloads.

This is *not* an R5 runtime safety gate. It fails only CI when a pin points
at a different file; network failure is explicitly classified NETWORK_ERROR.
"""
import hashlib
import pathlib
import re
import urllib.error
import urllib.request
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
SCRIPT=(ROOT/"r5/stage-r5-from-termux.sh").read_text()
BASE="https://raw.githubusercontent.com/indila334-lab/jacob-mini2/"
def var(name):
 m=re.search(r"^"+re.escape(name)+r"=([0-9a-f]{40,64})$", SCRIPT,re.M)
 if not m:raise AssertionError("MISSING_STAGE_PIN "+name)
 return m.group(1)
def http_get(url):
 try:
  request=urllib.request.Request(url,headers={"User-Agent":"jacob-r5-stage-actual-fetch-CI"})
  with urllib.request.urlopen(request,timeout=45) as resp:
   if resp.status!=200:raise AssertionError("HTTP_STATUS_INVALID "+str(resp.status))
   return resp.read()
 except (urllib.error.URLError,TimeoutError) as err:
  raise AssertionError("NETWORK_ERROR fetching exact pinned url: "+str(err)) from err
def git_blob(data):
 return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()

class R5ActualDownloads(unittest.TestCase):
 def check_source(self,path,expectedvar):
  matches=re.findall(r'https://raw.githubusercontent.com/indila334-lab/jacob-mini2/[0-9a-f]{40}/'+re.escape(path),SCRIPT)
  self.assertEqual(len(matches),1,"STAGE_SOURCE_URL_MISSING_OR_AMBIGUOUS "+path)
  url=matches[0]
  data=http_get(url)
  self.assertEqual(git_blob(data),var(expectedvar),"PINNED_REMOTE_BLOB_MISMATCH "+path)
  self.assertEqual(data,(ROOT/"r5"/path.split("/")[-1]).read_bytes(),"MAIN_DIFFERS_FROM_DOWNLOADED_STAGE_FILE "+path)
  self.assertEqual(data[:2],b"#!")
  print("R5_STAGE_ACTUAL_HTTP_SOURCE_VERIFIED",url,"blob="+git_blob(data))
 def test_actual_controller_download_unchanged_and_syntax_verified(self):
  self.check_source("r5/v2-dialogue-trial-r5.sh","controllerblob")
 def test_actual_auto_restoring_guardian_download_unchanged(self):
  self.check_source("r5/v2-guardian-signal-r5.sh","guardianblob")
 def test_actual_published_go_release_binary_not_just_name(self):
  urls=re.findall(r'https://github.com/indila334-lab/jacob-mini2/releases/download/[^"\s]+/jacob-auto-connector-arm',SCRIPT)
  self.assertEqual(len(urls),1)
  data=http_get(urls[0])
  self.assertGreater(len(data),1024*1024,"GO_RELEASE_NOT_AN_ARM_ELF")
  self.assertEqual(data[:4],b"\x7fELF","GO_RELEASE_NOT_ELF")
  self.assertEqual(data[4],1,"GO_RELEASE_NOT_32BIT_ELF")
  self.assertEqual(int.from_bytes(data[18:20],"little"),40,"GO_RELEASE_NOT_ARM")
  got=hashlib.sha256(data).hexdigest()
  self.assertEqual(got,var("newgo"),"GO_RELEASE_BINARY_SHA_MISMATCH")
  print("R5_STAGE_ACTUAL_GO_ARM_ELF_VERIFIED",urls[0],"sha256="+got)
if __name__=="__main__":
 unittest.main()
