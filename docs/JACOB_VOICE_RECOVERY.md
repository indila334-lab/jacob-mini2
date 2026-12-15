# Восстановление копии Jacob Voice после сбоя в Termux

Запуск `c6c5e59239fb62da62f5f34f` [уже восстановлен](../recovery/baselines/voice-5/). Повторять для него ничего не требуется. Эта инструкция относится только к [выпуску Jacob Voice](https://github.com/indila334-lab/jacob-mini2/commit/39e2249cef124f426a6472a31f74597a23dc28b6) и к случаю, когда последним запуском остаётся нужная проба.

Показание `LINK_API=absent` означает, что Python на телефоне не поддерживает создание жёстких ссылок. Самостоятельная запись результата на Mini 2 завершается до копирования в Termux. [Средство восстановления](../natural/termux/Jacob-Recover-Voice.py) читает текущий номер запуска, проверяет релиз, комплект и манифест через существующий SSH. Устройство оно не изменяет. На телефоне использует проверенный оригинальный установщик и сохраняет независимую копию, сверяя каждый файл. Не запускает голос и не читает содержимое настроек XiaoZhi или Яндекса.

```sh
cd ~ && python -c 'import hashlib,pathlib,sys,urllib.request as u; b=u.urlopen("https://raw.githubusercontent.com/indila334-lab/jacob-mini2/a9829cbca8fbbff751aa8e96d0e4f234ad695b56/natural/termux/Jacob-Recover-Voice.py",timeout=60).read(); hashlib.sha256(b).hexdigest()=="440c79945c47e19e8b14006add703f94fefd8add3e55abf936f09eea1d85799d" or sys.exit("SHA256_ERROR"); pathlib.Path("Jacob-Recover-Voice.py").write_bytes(b)' && python ~/Jacob-Recover-Voice.py
```

Успех подтверждают `NATURAL_TRIAL_SAVED`, `STOCK_RESTORE=confirmed`, `MANIFEST`, `VOICE_COPY_VERIFIED files=16` и `PHONE_SHA256`. При отсутствии проверенного снимка новая база не создаётся. Не публикуйте личные данные, приглашение SSH с адресом или журналы диалога.
