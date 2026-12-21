# 🔐 SSH с компьютера на телефон: собственная Mini 2

[← Установка с нуля](INSTALL_FROM_ZERO.md) · [Прошивка .46](MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md) · [Duo1](DUO1_PHONE_GUIDE.md)

**Задача:** после получения `0.369.1.46.4778262943.20261013.299` и `uid=0(root)` через ADB настроить постоянный SSH **только по собственным ключам**, затем передать право входа своему телефону с Termux. Не нужно копировать приватный ключ с ПК на телефон.

Требуются: **своя** Mini 2, доступ по ADB с ПК после обновления .46, Windows + WSL/Ubuntu или Linux, домашний роутер и Termux на своём телефоне. Команды для ПК запускаются **на ПК**, а для Termux **на телефоне**.

## 1. Проверьте уже полученный root ADB

**ПК / Ubuntu:**

```sh
adb devices
adb shell id
adb shell cat /system/vendor/quasar/version_full
```

Должно быть `uid=0(root)` и ровно `0.369.1.46.4778262943.20261013.299`. Если этого нет, сначала выполните [восстановление .46](MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md). **Не делайте нового сброса ради SSH.**

## 2. Создайте два разных ключа владельца

**ПК / Ubuntu:** создайте пару для ПК. Если ваш ключ уже существует, **не запускайте команду повторно**.

```sh
test -e "$HOME/alice-mini2-key" || ssh-keygen -t ed25519 -N '' -f "$HOME/alice-mini2-key"
chmod 600 "$HOME/alice-mini2-key"
```

**Телефон / Termux:** собственный ключ для телефона, без копирования приватного ключа ПК:

```sh
pkg install openssh
test -e "$HOME/alice-mini2-phone" || ssh-keygen -t ed25519 -N '' -f "$HOME/alice-mini2-phone"
chmod 600 "$HOME/alice-mini2-phone"
cat "$HOME/alice-mini2-phone.pub"
```

Появится одна строка, начинающаяся с `ssh-ed25519`. **Это публичный ключ.** Перенесите только её на свой компьютер, например через собственный текстовый файл в папке «Документы», и сохраните в Ubuntu под названием `$HOME/alice-mini2-phone.pub`. Проверка на ПК:

```sh
ssh-keygen -lf "$HOME/alice-mini2-phone.pub"
```

В публичный репозиторий не отправляйте ни публичные ключи, ни приватные, ни адрес колонки. Приватные файлы без окончания `.pub` остаются строго на своих устройствах.

## 3. Если SSH на колонке ещё нет: настройте доступ по ключам

**Этот раздел выполняется на ПК с действующим root ADB**. Для уже работающего SSH можно пропустить установку сервера и перейти к добавлению ключа телефона (пункт 4).

Мы использовали ARM-вариант **Dropbear** и `dropbearkey` из [Marker284/yandex-station-binaries](https://github.com/Marker284/yandex-station-binaries), порт **2222**. Перед исполнением проверьте происхождение бинарников и соответствие архитектуре вашей Mini 2.

```sh
git clone https://github.com/Marker284/yandex-station-binaries.git "$HOME/alice-ssh"
adb shell 'mkdir -p /data/opt/bin /data/opt/etc/dropbear /data/local/tmp'
adb push "$HOME/alice-ssh/bin/dropbear" /data/opt/bin/dropbear
adb push "$HOME/alice-ssh/bin/dropbearkey" /data/opt/bin/dropbearkey
adb shell 'chmod 700 /data/opt/bin/dropbear /data/opt/bin/dropbearkey'
adb shell '/data/opt/bin/dropbearkey -t ed25519 -f /data/opt/etc/dropbear/hk_ed25519'
```

Если SSH host key уже есть, **не генерируйте другой**, иначе старые записи `known_hosts` перестанут совпадать.

### Разрешите вход двум своим ключам

**ПК:** при доступном root ADB загрузите **только публичные ключи** во временную папку колонки:

```sh
adb push "$HOME/alice-mini2-key.pub" /data/local/tmp/pc-owner.pub
adb push "$HOME/alice-mini2-phone.pub" /data/local/tmp/phone-owner.pub
```

**ПК:** в интерактивном `adb shell`, где виден `#`, выполните:

```sh
mount -o remount,rw /
mkdir -p /root/.ssh
chmod 700 /root/.ssh
cat /data/local/tmp/pc-owner.pub /data/local/tmp/phone-owner.pub >> /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
rm /data/local/tmp/pc-owner.pub /data/local/tmp/phone-owner.pub
sync
mount -o remount,ro /
```

Закрепление именно этих прав и каталога на Mini 2 описано в [оригинальной инструкции SSH](https://github.com/Marker284/yandex-station-extended/blob/main/docs/start/ssh.md#вход-по-ключу-вместо-пустого-пароля). Не перезаписывайте `authorized_keys`, если в нём уже есть другие ваши ключи.

### Включите Dropbear **без пароля**

На ПК в Ubuntu создайте файл `$HOME/S99zdropbear` с таким содержимым:

```sh
#!/bin/sh
DB=/data/opt/bin/dropbear
HK=/data/opt/etc/dropbear/hk_ed25519
case "$1" in
  start)
    [ -x "$DB" ] && [ -s "$HK" ] || exit 1
    pidof dropbear >/dev/null 2>&1 || "$DB" -r "$HK" -p 2222 -s
    ;;
  stop) killall dropbear 2>/dev/null ;;
esac
exit 0
```

Передайте его на колонку:

```sh
adb push "$HOME/S99zdropbear" /data/local/tmp/S99zdropbear
adb shell
```

Затем в открытом root shell Mini 2:

```sh
mount -o remount,rw /
cp /data/local/tmp/S99zdropbear /etc/init.d/S99zdropbear
chmod 755 /etc/init.d/S99zdropbear
sync
mount -o remount,ro /
/etc/init.d/S99zdropbear start
```

В отличие от примеров с `-B` (вход с пустым паролем), здесь стоит **`-s`: парольные входы выключены, допускаются только уже добавленные ключи**. Не открывайте порт 2222 или ADB 5555 в интернет.

## 4. Добавьте ключ телефона, если SSH с ПК уже работает

Если этап 3 уже сделан раньше, не трогайте Dropbear и не создавайте host key заново. Достаточно добавить публичный ключ телефона **по существующему доверенному SSH ПК**:

```sh
STATION_IP='<ЛОКАЛЬНЫЙ_IP_ВАШЕЙ_КОЛОНКИ>'
ssh -i "$HOME/alice-mini2-key" -p 2222 root@"$STATION_IP" \
  'mount -o remount,rw / && mkdir -p /root/.ssh && chmod 700 /root/.ssh && cat >> /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys && sync && mount -o remount,ro /' \
  < "$HOME/alice-mini2-phone.pub"
```

**Используйте либо пункт 3, либо пункт 4 для добавления ключа телефона.** Не вставляйте один ключ повторно, это только создаст дубликат.

## 5. Проверьте подлинность SSH-хоста и войдите с Termux

На **ПК**, где SSH-хост уже доверен, получите отпечаток ключа Mini 2 из самого устройства:

```sh
STATION_IP='<ЛОКАЛЬНЫЙ_IP_ВАШЕЙ_КОЛОНКИ>'
ssh -i "$HOME/alice-mini2-key" -p 2222 root@"$STATION_IP" \
  '/data/opt/bin/dropbearkey -y -f /data/opt/etc/dropbear/hk_ed25519' \
  | grep '^ssh-ed25519 ' > "$HOME/mini2-trusted-host.pub"
ssh-keygen -lf "$HOME/mini2-trusted-host.pub"
```

На **телефоне / Termux** проверьте **тот же отпечаток SHA256**, до добавления в известные хосты:

```sh
STATION_IP='<ЛОКАЛЬНЫЙ_IP_ВАШЕЙ_КОЛОНКИ>'
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
ssh-keyscan -p 2222 -t ed25519 "$STATION_IP" > "$HOME/mini2-scanned-host"
ssh-keygen -lf "$HOME/mini2-scanned-host"
```

Только после совпадения с доверенным отпечатком ПК:

```sh
cat "$HOME/mini2-scanned-host" >> "$HOME/.ssh/known_hosts"
chmod 600 "$HOME/.ssh/known_hosts"
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -i "$HOME/alice-mini2-phone" -p 2222 root@"$STATION_IP" \
  'id; cat /system/vendor/quasar/version_full'
```

Успех: `uid=0(root)` и **точная полная версия .46**. После этого телефон готов к [Duo1](DUO1_PHONE_GUIDE.md#termux).

## 6. Сохраните доступ перед возвращением обычного интернета

В нашей успешной цепочке после получения root мы использовали **`persistence.py` из [hu553in/yandex-station-root](https://github.com/hu553in/yandex-station-root)** для сохранения ADB-маркеров и отключения `updatesd` из launcher. Инструмент создаёт оригинальные резервные копии файлов до изменения. Это было сделано **после** появления root и **до** возврата обычного DNS.

**ПК / Ubuntu (только при уже работающем ADB root, не в Termux):**

```sh
test -d "$HOME/yandex-station-root" || git clone https://github.com/hu553in/yandex-station-root.git "$HOME/yandex-station-root"
cd "$HOME/yandex-station-root"
STATION_IP='<ЛОКАЛЬНЫЙ_IP_ВАШЕЙ_КОЛОНКИ>'
python3 persistence.py --serial "$STATION_IP:5555" install-adb
python3 persistence.py --serial "$STATION_IP:5555" disable-updates
python3 persistence.py --serial "$STATION_IP:5555" status
```

Контроль перед дальнейшими изменениями: `Firmware 0.369.1.46.4778262943.20261013.299`, `ADB guard installed` и `OTA disabled in launcher configuration`. Это снимает штатный `updatesd` из конфигурации запуска, **но не доказывает блокировку абсолютно всех путей OTA**.

Сохраните копии оригиналов **на компьютер**:

```sh
mkdir -p "$HOME/alice-mini2-backup"
adb pull /system/vendor/quasar/activate_adb.root_original.sh "$HOME/alice-mini2-backup/"
adb pull /system/vendor/quasar/launch.root_original.json "$HOME/alice-mini2-backup/"
```

Не публикуйте копии и не подменяйте файлы между разными устройствами. Если инструмент сообщил ошибку, **не повторяйте перезагрузку и не возвращайте обычный DNS**, пока не понятен фактический статус.

После того как **обе ключевые сессии SSH (ПК и Termux) проверены**, оригиналы сохранены и состояние guard подтверждено, можно вернуть исходный DNS в роутере по [разделу 9 истории](MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md#9-вернуть-обычный-dns-домашней-сети).

На нашей Mini 2 root SSH пережил один reboot. **Не проводите пробный reboot, пока не проверены доступы, автозапуск Dropbear и способ восстановления**. На другом устройстве это отдельная проверка.
