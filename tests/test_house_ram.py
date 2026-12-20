"""One lighting session on a private BusyBox model. No real services."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

import test_switch_ram as ram

KIT = Path(os.environ.get("JACOB_HOUSE_ZIP", ram.build.NATURAL/"termux/Jacob-House-RAM.zip"))

AGENT = b'''#!/bin/sh
set -eu
[ "$1" = home-lights ] && [ "$JACOB_OWNER" = mini2-house ]
d=$2; run=$3; release=$4
[ -s "$d/client.json" ] || exit 4
rm "$d/client.json"
row='{"GROUP3_ON":{"Role":"extra3","On":true,"Before":"00","After":"11","Route":"GROUP","Turn":1,"Done":2,"Result":"OK"}}'
emit(){
 printf '{"Run":"%s","Release":"%s","State":"%s","Serial":%s,"Turns":%s,"Last":"","Missed":0,"Rows":%s}\\n' "$run" "$release" "$1" "$2" "$3" "$4" > "$d/new"
 mv "$d/new" "$d/status.json"
}
emit ARMED 1 0 '{}'
i=0
while [ ! -f "$d/stop" ] && [ ! -f "$d/wake" ]; do
 sleep 0.1
 i=$((i+1)); [ "$i" -le 90 ] || exit 6
done
if [ -f "$d/stop" ]; then emit STOPPED 2 0 '{}'; else emit FINISH 2 1 "$row"; fi
'''


class House(unittest.TestCase):
    archive=KIT
    agent=AGENT
    def test_inventory(self):
        with zipfile.ZipFile(self.archive) as z:
            items = {name: z.read(name) for name in z.namelist()}
        self.assertEqual(items.pop("SHA256SUMS"), ram.build.manifest(items))
        info = json.loads(items["release.json"])
        self.assertEqual(info["flash_kib"], 0)
        self.assertFalse(info["hardware_verified"])
        self.assertEqual(info["stock_service"], "required")
        _, pins, sums = ram.build.unpack(items["__main__.py"])
        self.assertEqual(sums, items["DEVICE.sha256"])
        self.assertEqual(set(pins), {"agent","house.sh","pcm-output-armhf"})
        self.assertEqual(pins,info["sha256"])
        self.assertEqual(pins["house.sh"],ram.build.sha(items["source/natural/ram/house.sh"]))
        self.assertEqual(info["installer_sha256"],ram.build.sha(items["__main__.py"]))
        for bad in (b"trial.sh", b"/etc/init.d", b"quasar/q ", b"killall ", b"pkill "):
            self.assertNotIn(bad,items["source/natural/ram/house.sh"]+items["__main__.py"])

    def test_complete(self):
        self.launch("normal")

    def test_interrupt(self):
        self.launch("interrupt")

    def test_missing_channel(self):
        self.launch("no_input")

    def test_muted(self):
        self.launch("muted")

    def launch(self,mode):
        m=ram.Model()
        self.addCleanup(m.doCleanups)
        with patch.object(ram,"ZIP",self.archive):
            m.setUp()
        m.files.pop("capture")
        m.files["agent"]=self.agent
        if mode=="no_input":
            m.files["agent"]=self.agent.split(b"emit ARMED")[0]+b"emit NO_CHANNEL 1 0 '{}'\nexit 6\n"
        if mode=="muted":
            (m.root/"gpio").write_text("0")
        m.repin()
        a=m.a
        a["connection"]=lambda host:m.ssh
        a["files_for_trial"]=lambda:m.files
        a["fetch_home"]=lambda token:{"devices":[]}
        (a["HOME"]/"xiaozhi_test.json").write_text(json.dumps(dict(uuid="fixture",mac="fixture")))
        ws=dict(url="wss://example.invalid",token="fixture")
        (a["HOME"]/"xiaozhi_response.json").write_text(json.dumps(dict(websocket=ws)))
        f=a["home_path"](a["HOME"])
        f.parent.mkdir(parents=True,exist_ok=True)
        words={"коридор":"extra3","кухня":"extra2","люстра":"extra1"}
        lights={k:[dict(id=k+"-"+str(j),type="devices.types.light") for j in range(v)] for k,v in a["COUNTS"].items()}
        private=json.dumps(dict(token="fixture",lights=lights,words=words))
        f.write_text(private)
        f.chmod(0o600)
        send=a["manage"]
        calls=[]
        def manage(ssh,run,command,secret=b""):
            calls.append(command)
            if command=="trial":
                obj=json.loads(secret)
                self.assertEqual(obj["home"]["lights"],lights)
                self.assertFalse(obj["home"]["direct_lights"])
                self.assertEqual(obj["home"]["words"]["свет в коридоре"],"extra3")
            result=send(ssh,run,command,secret)
            if command=="poll" and '"State":"ARMED"' in result and "stop" not in calls and "wake" not in calls:
                if mode=="interrupt":
                    raise KeyboardInterrupt
                calls.append("wake")
                send(ssh,run,"wake")
            return result
        a["manage"]=manage
        self.addCleanup(os.umask,os.umask(0o077))
        with patch.object(sys,"argv",[str(self.archive),"--trial"]), redirect_stdout(io.StringIO()) as out, \
                patch.object(a["secrets"],"token_hex",side_effect=lambda n:"1"*24 if n==12 else os.urandom(n).hex()):
            if mode=="muted":
                with self.assertRaises(SystemExit):
                    a["main"]()
                self.assertIn("JACOB_ERROR=muted",out.getvalue())
            else:
                a["main"]()
                for opt in ("--status","--resume","--stop"):
                    sys.argv[1]=opt
                    a["main"]()
        self.assertEqual(calls.count("trial"),1)
        self.assertFalse((m.root/"calls").exists())
        self.assertTrue((m.root/"running").exists())
        self.assertEqual(m.snapshot(),m.flash)
        self.assertEqual(f.read_text(),private)
        self.assertFalse((m.d/"client.json").exists())
        self.assertNotIn("fixture",out.getvalue())
        if mode=="muted":
            return
        dest=a["root"]()/("house-"+m.run_id)
        self.assertTrue((dest/"PHONE.sha256").exists())
        self.assertIn("HOUSE_COPY_VERIFIED files=7",out.getvalue())
        self.assertIn("ALICE_UP",out.getvalue())
        record=json.loads((dest/"house.json").read_bytes())
        self.assertNotIn("fixture",str(record))
        if mode=="normal":
            if "Answers" in record["result"]:
                self.assertIn("Итог сеанса · голосовых ответов 2 · команд свету 1",out.getvalue())
            self.assertIn("переход 2/2",out.getvalue())
            self.assertIn("не проверено",out.getvalue())
            self.assertEqual(record["result"]["Turns"],1)
        else:
            self.assertEqual(record["result"]["Turns"],0)
            self.assertEqual(record["result"]["State"],"STOPPED" if mode=="interrupt" else "NO_CHANNEL")



class House2(House):
    archive=ram.build.NATURAL/"termux/Jacob-House2-RAM.zip"
    agent=AGENT.replace(b'"Missed":0,', b'"Missed":0,"Trigger":"NAME","WakeCount":1,"Cue":"PLAYED","ArmedMS":3700,"InputMS":279,"ReplyMS":1620,"ReplyCount":1,')

    def test_clock_labels(self):
        with patch.object(ram,"ZIP",self.archive):
            a=ram.load()
        doc=dict(Run="a"*24, Release=a["RELEASE"], Serial=3, Turns=0, Last="TIMEOUT",
                 Missed=1, State="LISTENING", Rows={}, Trigger="BUTTON", WakeCount=1, Cue="SCREEN",
                 ArmedMS=3300, InputMS=35, ReplyMS=45000, ReplyCount=1)
        screen=a["Screen"]()
        with redirect_stdout(io.StringIO()) as out:
            for n in (3,4):
                doc["Serial"]=n
                screen.show(a["checked_house"](json.dumps(doc),doc["Run"]))
        for text in ("Enter · от начала ожидания 3.3 с", "35 мс", "без сигнала", "45.0 с"):
            self.assertEqual(out.getvalue().count(text),1)
        doc["Trigger"]="not allowed"
        with self.assertRaises(ValueError):
            a["checked_house"](json.dumps(doc),doc["Run"])


class House3(House):
    archive=ram.build.NATURAL/"termux/Jacob-House3-RAM.zip"
    agent=House2.agent.replace(b'"Missed":0,',b'"Missed":0,"Answers":2,')
