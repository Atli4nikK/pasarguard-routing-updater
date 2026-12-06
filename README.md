# routing-updater для PasarGuard

Модуль в целом — **AGPL-3.0-only**, см. `LICENSE`.
Авторство и MIT-уведомление исходного проекта сохранены в
`NOTICE`; MIT-условия относятся к заимствованным частям. Прежние MIT-версии сохраняют
прежние разрешения.

Свежий routing-профиль и geo-базы (`geosite.dat`, `geoip.dat`) для клиентов **Happ**,
**INCY** и **FixErrorVPN** на официальной PasarGuard, без патчей панели. Порт идеи
[remnawave-routing-updater](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater)
(MIT) с Remnawave на API PasarGuard. Доступны Docker Compose и systemd.

## Установка одной командой

Новая установка через Docker (Linux, Docker Engine с плагином Compose, Python 3 и curl):

```bash
curl -fsSL https://raw.githubusercontent.com/Atli4nikK/pasarguard-routing-updater/master/install.sh | sudo bash
```

Вариант через systemd (Linux, systemd, Python 3 и curl):

```bash
curl -fsSL https://raw.githubusercontent.com/Atli4nikK/pasarguard-routing-updater/master/install.sh | sudo bash -s -- --runtime systemd
```

От root `sudo` можно убрать. При удалённой установке нужен терминал `ssh -t`.
Мастер запросит URL API, логин, скрытый пароль и публичный адрес раздачи баз.
Сначала выполняется `check`; после него мастер отдельно спрашивает разрешение
включить расписание. Ответ по умолчанию — нет. `check` получает API-токен и читает
настройки, может сохранять локальный кеш источников, но не изменяет настройки API
и не публикует собранные базы. Nginx и сертификаты устанавливаются отдельно.

Для своего профиля передайте `--template /root/template.json`. Автоматическая установка:

```bash
curl -fsSL https://raw.githubusercontent.com/Atli4nikK/pasarguard-routing-updater/master/install.sh | sudo bash -s -- --non-interactive --config /root/routing-updater.env --template /root/template.json
```

Только явный флаг `--enable` разрешает автоматическому установщику включить
расписание с записью в API. До этого настройте раздачу Nginx и проверьте профиль.
Для проверки архива без установки: та же команда с `bash -s -- --check-source` без sudo.
Существующую стандартную systemd-установку мастер распознаёт и обновляет в прежнем
режиме. Установки с собственными именами/путями обслуживаются вручную по старой схеме.

## Docker: устройство и обслуживание

Мастер размещает Compose в `/opt/pasarguard-routing-updater-docker`:

- `routing-updater.env` — секреты, права `0600`; не попадают в образ или Compose environment.
- `template.json` — профиль, только чтение в контейнере.
- `data/` — базы, кеш, состояние и backup; остаётся после удаления контейнера.

Укажите HTTPS URL API, доступный из контейнера. `localhost` обозначает сам контейнер,
поэтому установщик отклоняет такой адрес. В образе только Python и стандартная
библиотека. После чтения защищённой конфигурации процесс сбрасывает права до
UID/GID 10001, без capabilities. Порты и Docker socket не пробрасываются.
Все Docker-команды ниже выполняются из каталога установки:

```bash
# Проверка без записи в API:
sudo docker compose -p pasarguard-routing-updater run --rm updater check
# Один запуск с применением изменений:
sudo docker compose -p pasarguard-routing-updater run --rm updater run
# Включить расписание (первый запуск сразу, далее раз в час):
sudo docker compose -p pasarguard-routing-updater --profile enabled up -d scheduler
sudo docker compose -p pasarguard-routing-updater logs --tail 100 scheduler
# Остановить и удалить контейнеры, сохранив настройки и data:
sudo docker compose -p pasarguard-routing-updater --profile enabled down
```

Интервал задаётся `RU_INTERVAL_SECONDS=3600` в env, минимум 60 секунд, отсчитывается
после завершения прохода. При ошибке следующий проход повторяется через интервал;
ошибки видны в logs. Общая файловая блокировка не допускает параллельных Docker
запусков на одном `data/`. Внешние systemd-установки с другими каталогами эта
блокировка не охватывает: не включайте два updater для одной панели.

Для ручной установки из Git: создайте `data/` с владельцем `10001:10001`, скопируйте
`panel/routing-updater.env.example` в `routing-updater.env` (права `0600`), а
`panel/template.json` в `template.json` (права `0644`); заполните настройки, затем
выполните `docker compose -p pasarguard-routing-updater build updater` и `check` выше.
Внутренние пути шаблона и данных runner задаёт сам. Значения env не интерполируются;
списки можно писать через пробел, пароли с пробелами и кавычками удобнее задавать мастером.

Для Nginx используйте пример ниже, заменив alias на
`/opt/pasarguard-routing-updater-docker/data/$1`. Каталоги установки и данных создаются
с правами `0755`, файл env остаётся `0600`. Не публикуйте весь `data/`: там находятся
backup настроек с правами `0600`.

Перед обновлением остановите scheduler командой `down` выше и повторите установку.
Мастер создаёт адресный backup в `/var/backups/pasarguard-routing-updater`, не копируя
большой `data/`. Прежний образ остановленного scheduler сохраняется отдельным тегом
в `image-before.txt`. После `check` включите расписание снова. Откат кода: остановите
Compose, восстановите файлы из backup, перетегируйте сохранённый образ как
`pasarguard-routing-updater:local`, запустите scheduler с `--no-build`.
Откат настроек панели выполняется отдельно, командами `restore`:

```bash
sudo docker compose -p pasarguard-routing-updater run --rm updater restore /data/backups/subscription-ДАТА.json
```

Удаление контейнера не возвращает уже применённые заголовки подписок.
Для перехода с systemd остановите и отключите прежний timer, дождитесь завершения
service, сохраните настройки и укажите их через `--config`, профиль через `--template`.
Старый сервис автоматически не удаляется. Для отката остановите Compose и верните
прежнее расписание.

## Зачем

Happ и INCY получают routing-профиль из заголовка подписки `routing`
(`happ://routing/onadd/<base64 JSON>`). В профиле лежат ссылки на geo-базы. Клиент
скачивает базы и по ним разбирает `geosite:…` / `geoip:…` — **и в правилах профиля, и в
Xray JSON, который отдаёт панель**. Что может пойти не так:

- база урезана: в `geosite:category-ru` нет Ozon, Wildberries, Госуслуг — их трафик молча
  уходит в прокси, а на нодах, где российский выход закрыт, не открывается совсем;
- в базе нет категории, на которую ссылается профиль или Xray JSON, — профиль у клиента
  не запускается (у INCY — ошибка `EOF`);
- GitHub у клиента недоступен — базы не скачиваются;
- полная база (10–90 МБ) не помещается в память VPN-расширения iOS.

Модуль собирает свои маленькие базы ровно из нужных категорий, отдаёт их с домена
подписки и держит заголовок `routing` в правилах подписки актуальным.

## Как работает

```
источники баз (GitHub/CDN) ──> routing_updater.py ──> RU_OUTPUT_DIR/
                                     │                 routing.json, geosite.dat, geoip.dat, *.sha256
                                     │                       ^ nginx отдаёт с домена подписки
                                     └── API: GET/PUT /api/settings ──> панель ── заголовок routing ──> клиенты
```

Один запуск (`run`, по systemd timer):

1. Категории = `geosite:`/`geoip:` из шаблона профиля + из Xray JSON-шаблонов клиентов в
   панели (`GET /api/client_templates`) + `RU_EXTRA_*`.
2. Скачивает источники (условный запрос с ETag) и собирает базы только из этих категорий.
   Источников может быть несколько: **одноимённые категории сливаются**, поэтому категорию,
   которой нет в основной базе, можно взять из дополнительной. Если категории нет ни в одном
   источнике — запуск прерывается, **панель не трогается**.
3. Пишет `<база>.sha256` (Happ проверяет базу по нему) и `routing.json` (autorouting INCY).
4. `LastUpdated` меняется только при изменении баз или шаблона — тогда клиенты перекачивают
   базы. Иначе панель не переписывается и клиенты ничего не качают.
5. Находит правило подписки, которое реально сработает для клиента (первое, чей `pattern`
   совпадает с его User-Agent через `re.match`, как у панели), и пишет туда `routing`
   (`RU_AUTOROUTING=only` — INCY / FixErrorVPN вместо `routing` получают `autorouting`:
   профиль по ссылке на `routing.json`, INCY сам проверяет его раз в 30 минут; `true` — оба
   заголовка, INCY при этом заводил два профиля; по умолчанию `false`). Если срабатывает только общее правило (catch-all),
   создаёт правило клиента прямо над ним с тем же `target`. Прочие правила и заголовки не
   меняются. Перед записью прежняя секция `subscription` сохраняется в `backups/`.

## Ручная установка systemd

Мастер выше оставляет timer выключенным до согласия. Старый низкоуровневый
`panel/routing-updater.sh install` по умолчанию сразу включает timer;
для подготовки без запуска используйте `RU_ENABLE_TIMER=false`.

Перед обновлением через мастер остановите и отключите timer, затем дождитесь
завершения текущего service:

```bash
sudo systemctl disable --now pasarguard-routing-updater.timer
sudo systemctl status pasarguard-routing-updater.service
```

Мастер сохраняет код, unit и настройки в `/var/backups/pasarguard-routing-updater`.
После проверки он предложит снова включить timer. Для отката восстановите файлы
из нужного backup, выполните `systemctl daemon-reload` и включите прежний timer.

На машине, откуда доступен API панели (обычно сама панель):

```bash
sudo ./panel/routing-updater.sh install
sudo nano /etc/pasarguard-routing-updater/routing-updater.env     # адрес панели, логин, RU_PUBLIC_BASE
sudo nano /etc/pasarguard-routing-updater/template.json           # свой профиль
sudo /usr/local/sbin/pasarguard-routing-updater --env /etc/pasarguard-routing-updater/routing-updater.env check
```

`check` всё посчитает и покажет план (категории, размеры баз, какие правила изменятся),
ничего не записывая. Затем настройте nginx (ниже) и запустите:

```bash
sudo systemctl start pasarguard-routing-updater.service
journalctl -u pasarguard-routing-updater -n 50
sudo ./panel/routing-updater.sh check
```

Клиент применит новый профиль при следующем обновлении подписки.

### nginx

Отдавайте файлы с домена подписки, **только перечисленные имена** (в каталоге лежат ещё
backup секции подписки и кэш — их наружу не отдавать). Блок — в `server { … }` домена
подписки, до общего `location /`:

```nginx
location ~ ^/routing/(routing\.json|geo(site|ip)\.dat(\.sha256(sum)?)?)$ {
    alias /var/lib/pasarguard-routing-updater/$1;
    default_type application/octet-stream;
    types { application/json json; }
    add_header Cache-Control "no-cache" always;
}
```

и `RU_PUBLIC_BASE=https://<домен подписки>/routing`. Проверка:
`nginx -t && systemctl reload nginx`, затем `routing-updater.sh check`.

Не занимайте префикс `/api/` — там API PasarGuard.

## Шаблон профиля

`panel/template.json` — пример. Поля как у Happ/INCY (`DirectSites`, `ProxySites`,
`BlockSites`, `DirectIp`, …, DNS). `LastUpdated` не пишите — его ставит модуль. При
`RU_PUBLIC_BASE` ссылки `Geositeurl`/`Geoipurl` заменяются на ваши.

Любая `geosite:`/`geoip:` категория из шаблона должна быть в источниках, иначе запуск
остановится с перечнем недостающих. Категории, которых нет в основной базе, берите из
дополнительного источника через `RU_GEOSITE_SOURCES="<основная> <дополнительная>"`.

## Откат настроек панели в systemd-версии

```bash
ls /var/lib/pasarguard-routing-updater/backups/
sudo /usr/local/sbin/pasarguard-routing-updater --env /etc/pasarguard-routing-updater/routing-updater.env \
     restore /var/lib/pasarguard-routing-updater/backups/subscription-<время>.json
```

## Удаление systemd-версии

`sudo ./panel/routing-updater.sh uninstall` — убирает скрипт и юниты. Настройки, базы и
backup остаются; заголовок `routing` в правилах панели тоже (он просто больше не обновляется).
