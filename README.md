# ⏳ Экранное время для Windows (iOS Screen Time Style)

Красивое, быстрое и энергоэффективное приложение экранного времени для Windows в стиле **Apple iOS Screen Time**.

---

## ✨ Основные возможности

1. **Точный учёт экранного времени приложений**:
   - Автоматически распознает активное окно и процесс (`Google Chrome`, `Visual Studio Code`, `Telegram`, `Spotify`, `Steam`, `Игры` и т.д.).
   - Отображает реальные иконки установленных приложений Windows.
   - Автоматическая группировка по категориям (Браузеры, Разработка, Общение, Медиа, Игры, Продуктивность, Система).

2. **Интеллектуальный учёт активности (Idle / AFK детектор)**:
   - Если вы оставили окно (например, Google Chrome, видео или рабочий стол) открытым и отошли от компьютера, **время перестаёт засчитываться** при отсутствии нажатий клавиш и движений мыши.
   - Настраиваемый порог неактивности: 15 сек, 30 сек, 1 мин (по умолчанию), 2 мин, 5 мин, 10 мин.
   - В интерфейсе в реальном времени отображается индикатор статуса: *🟢 Активен* / *🟡 Режим ожидания (AFK)* с отсчетом секунд.

3. **Интерфейс в стиле Apple iOS Screen Time**:
   - Переключение между режимами: **«День»** и **«Неделя»**.
   - **Графики**:
     - *Режим «День»*: 24-часовой почасовой столбчатый график распределения активности.
     - *Режим «Неделя»*: 7 столбцов по дням недели (Пн, Вт, Ср, Чт, Пт, Сб, Вс) с пунктирной линией среднего времени за день и возможностью нажать на любой день для просмотра его детальной статистики.
   - **Фирменная многоцветная полоса категорий iOS**:
     - Синий — Браузеры
     - Оранжевый — Разработка
     - Зеленый — Общение и соцсети
     - Фиолетовый — Медиа и видео
     - Розовый/Красный — Игры
     - Индиго — Продуктивность и офис
     - Серый — Системные процессы и утилиты
   - **Список приложений**:
     - Иконка приложения.
     - Название и исполняемый файл.
     - Бейдж категории.
     - Время активности в часах и минутах.
     - Пропорциональная полоса прогресса.
     - Мгновенный поиск / фильтрация.

4. **Работа в фоновом режиме и системный трей**:
   - При нажатии на крестик окно сворачивается в системный трей (область уведомлений возле часов).
   - Иконка в трее с быстрым меню:
     - Открыть Экранное время
     - Текущий статус активности в реальном времени
     - Пауза / Возобновление трекинга
     - Полный выход
   - При клике на иконку в трее окно мгновенно восстанавливается на передний план.

5. **Автозапуск вместе с Windows**:
   - Переключатель в настройках приложения.
   - Регистрируется в `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
   - При старте системы запускается тихо в трей с флагом `--minimized` без всплывающего окна.

6. **Минимальное потребление ресурсов**:
   - Использует нативный Win32 API (`GetLastInputInfo`, `GetForegroundWindow`) с интервалом в 1 секунду.
   - Потребление процессора: **~0.0% CPU**.
   - Потребление оперативной памяти: минимальное, запись в локальную базу SQLite пачками каждые 5 секунд.
   - Когда окно свернуто в трей, рендеринг веб-интерфейса полностью приостанавливается.

---

## 🚀 Запуск приложения

## 🖥️ Виджет на рабочем столе через Rainmeter

Приложение автоматически интегрируется с **Rainmeter** (скин в стиле вашей текущей темы `illustro`):
- Виджет уже установлен и активирован прямо под блоком `RECYCLE BIN` на рабочем столе (`X=20, Y=288`).
- В режиме реального времени отображает:
  - **Status:** текущее активное приложение или статус *AFK (отошел)*, когда вы не трогаете мышь и клавиатуру.
  - **Today:** общее экранное время за сегодняшний день.
  - **Топ-3 приложения:** названия, время и графические шкалы активности.
- Клик по виджету на рабочем столе мгновенно открывает главное окно экранного времени.

---

### Вариант 1: Запуск от имени Администратора (Рекомендуется)
Просто запустите файл **`run.bat`** (или `run.pyw`).
Он автоматически запросит права Администратора Windows (UAC):
- С правами Администратора трекер сможет видеть абсолютно **все** запущенные процессы и игры (даже те, что запущены от админа, с защитой или античитом).
- В шапке приложения загорится зелёный бейдж `🛡️ Администратор`.

### Вариант 2: Запуск из командной строки
```bash
python main.py
```
*(Если запущено без прав админа, скрипт сам вызовет стандартный запрос UAC на повышение прав)*.

### Запуск в фоновом режиме (в трей):
```bash
python main.py --minimized
```

---

## ⚙️ Настройки

Нажмите на иконку шестеренки в верхнем правом углу окна приложения:
- **Порог неактивности (AFK)**: выбор времени до остановки таймера (от 15 секунд до 10 минут).
- **Запуск вместе с Windows**: включение / выключение автозагрузки.
- **Сворачивать в системный трей**: окно не закрывается, а уходит в трей.
- **Приостановить трекинг**: временная остановка подсчета.
- **Тема оформления**: Тёмная (iOS Dark) или Светлая (iOS Light).
- **Очистить историю активности**: сброс данных за все дни.

---

## 🔐 Code Signing Policy

Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

- **Maintainers & Approvers:** [`srazhadin`](https://github.com/srazhadin) (Committer, Reviewer, Approver)
- **Signing Workflow:** Official releases are built transparently from this public repository via [GitHub Actions](.github/workflows/release.yml) and submitted to SignPath for signing.

## 🛡️ Privacy Policy

- **Local-First Storage:** All application activity logs, window titles, limits, focus sessions, and eye-care progress are stored locally on your device (`%LOCALAPPDATA%\ScreenTime\screentime.db`, or `ScreenTime_Data\screentime.db` in Pocket mode).
- **Zero Telemetry:** Screen Time does not collect analytics, telemetry, or crash reports.
- **Optional Friends Sync (Opt-In):** Sharing screen time by Friend ID is strictly optional and mutual (accepted friendships only). You can hide any application or website locally in the **Privacy Center** before any summary is uploaded, enable Invisible Mode, or delete all data at any time in **Settings**.

## 📦 Installation & Uninstallation

- **Installer (`ScreenTime_Setup_v*.exe`):** Standard Windows installer with EULA, Desktop/Start Menu shortcut options, and automatic uninstaller in **Windows Settings → Apps → Installed apps** (automatically removes scheduled autostart task and IFEO blocks).
- **Pocket (`ScreenTime_Pocket_v*.exe`):** Portable single-file executable requiring no installation. To uninstall, simply close the app and delete the `.exe` file along with the `ScreenTime_Data` folder next to it.

## 📄 License

Distributed under the [MIT License](LICENSE).
