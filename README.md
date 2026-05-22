# Home Manager Agent for Home Assistant

A Home Assistant custom integration for tracking small household inventory: food, vegetables, soaps, detergents, medicine, pantry items, and anything else you want your home to remember.

The integration stores item names, categories, locations, quantities, purchase dates, expiry dates, low-stock thresholds, notes, and tags in MariaDB. It exposes Home Assistant services for adding, updating, consuming, removing, listing, and checking inventory, plus sensors for dashboards and automations.

## Current Capabilities

- Add or update inventory items from Home Assistant service calls.
- Track expiry dates, purchase dates, quantity, unit, category, location, tags, and notes.
- Store inventory in MariaDB from the start.
- Run an AppDaemon agent layer for daily reports, alerts, and command events.
- Consume or remove items when they are used.
- Move items between locations such as fridge, basement storage, bathroom, pantry, freezer, and laundry.
- List items by category, location, tag, expiry window, or low-stock status.
- Run a daily check for expired, expiring soon, and low-stock items.
- Create persistent notifications and optionally send a notification through your configured `notify.*` service.
- Expose dashboard sensors:
  - total item count
  - expired item count
  - expiring soon item count
  - low-stock item count
  - last daily check summary

## Installation

Copy `custom_components/home_manager_agent` into your Home Assistant `custom_components` directory.

Your Home Assistant folder should look like this:

```text
config/
  custom_components/
    home_manager_agent/
      __init__.py
      manifest.json
      sensor.py
      ...
```

Then add this to `configuration.yaml`:

```yaml
home_manager_agent:
  database:
    host: core-mariadb
    port: 3306
    username: inventory_user
    password: !secret inventory_db_password
    name: inventory_db
  expiry_warning_days: 7
  enable_daily_check: false
  notify_service:
    - notify.mobile_app_shivphone
    - notify.mobile_app_saiphone
  daily_check_time: "08:00:00"
```

And add this to `secrets.yaml`:

```yaml
inventory_db_password: your_password_here
```

Restart Home Assistant.

`notify_service` is optional. It can be one service or a list of services. If omitted, the integration still creates Home Assistant persistent notifications.

`enable_daily_check: false` is recommended when AppDaemon is installed, because AppDaemon will run the daily agent workflow. This avoids duplicate daily checks and duplicate notifications.

The integration creates this table automatically on first start:

```sql
inventory_items
```

See `examples/` for starter configuration, scripts, and a simple dashboard card.

For one paste-ready Home Assistant scripts file, use [examples/combined-scripts.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/combined-scripts.yaml).

For a full beginner-friendly rebuild manual covering MariaDB, Home Assistant, AppDaemon, Bubble Card, Cloudflare, OpenAI, and Alexa, see [docs/home_manager_full_setup_manual.md](/C:/Workspace/Inventory_Agent/Inventory_Agent/docs/home_manager_full_setup_manual.md). A PDF copy is included at [docs/home_manager_full_setup_manual.pdf](/C:/Workspace/Inventory_Agent/Inventory_Agent/docs/home_manager_full_setup_manual.pdf).

## AppDaemon Agent Layer

After the Home Assistant integration is working, copy [appdaemon/apps/home_manager_agent.py](/C:/Workspace/Inventory_Agent/Inventory_Agent/appdaemon/apps/home_manager_agent.py) into your AppDaemon `apps` folder and merge [appdaemon/apps/apps.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/appdaemon/apps/apps.yaml) into your AppDaemon `apps.yaml`.

The AppDaemon add-on needs `PyMySQL` too:

```yaml
python_packages:
  - PyMySQL==1.1.1
```

The AppDaemon app acts like the agent:

- sends a daily report at `daily_check_time`
- alerts when low-stock or expiring sensor counts increase
- reads MariaDB for rich inventory lists
- calls Home Assistant services for add/update/remove/consume actions
- listens for `home_manager_agent_command` events
- listens for natural-language `home_manager_agent_text_command` events when LLM is configured

Example command event:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: list
    category: vegetables
```

More AppDaemon examples are in [appdaemon/README.md](/C:/Workspace/Inventory_Agent/Inventory_Agent/appdaemon/README.md) and [examples/appdaemon-command-events.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/appdaemon-command-events.yaml).

## Natural Language With Cloud LLM

The AppDaemon agent can use a cloud LLM to translate natural language into safe structured inventory commands. The LLM does not write to MariaDB directly; it only returns JSON, and AppDaemon validates it before calling Home Assistant services.

Add this to the AppDaemon app config:

```yaml
llm:
  provider: openai
  api_key: !secret openai_api_key
  model: gpt-4o-mini
  timeout: 30
```

Add this to `secrets.yaml`:

```yaml
openai_api_key: your_api_key_here
```

Then fire natural-language events:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: Add 2 liters of milk to the fridge, expires next Friday
```

Delete and move commands execute immediately. Example scripts are in [examples/natural-language-command-scripts.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/natural-language-command-scripts.yaml).

## Low-End PC Settings

This project is designed to be light when configured this way:

```yaml
home_manager_agent:
  enable_daily_check: false
```

and in AppDaemon:

```yaml
cache_seconds: 60
max_items_in_message: 12
call_integration_daily_check: false
enable_dashboard_sensors: true
refresh_dashboard_on_start: true
dashboard_min_refresh_seconds: 30
watch_summary_sensors: false
```

What this means:

- No constant polling.
- No always-running LLM.
- MariaDB is read only when a command, dashboard refresh, alert, or daily check happens.
- Repeated dashboard/command reads within 60 seconds use AppDaemon cache.
- Bubble Card section sensors are written only when their content changes.
- Optional summary sensor watchers are disabled unless you set `watch_summary_sensors: true`.
- Long notifications are capped to 12 visible items.
- Only AppDaemon runs the daily workflow, so Home Assistant does not do a duplicate daily check.

The cloud LLM is used only when `home_manager_agent_text_command` is fired. Normal daily checks, dashboard popups, Alexa fixed scripts, and shopping suggestions do not call the LLM.

## Reset MariaDB Table

If `inventory_items` was created earlier for testing and you want a clean start, run:

```sql
USE inventory_db;
DROP TABLE IF EXISTS inventory_items;
```

Then restart Home Assistant. The integration will recreate the table with the correct schema.

The same SQL is saved at [examples/reset-inventory-table.sql](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/reset-inventory-table.sql).

## Bubble Card Dashboard

I added a ready-to-paste Bubble Card popup example at [examples/bubble-card-inventory-popups.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/bubble-card-inventory-popups.yaml).

It creates three popup sections:

- `Food_Inventory`
- `Available Vegetables and Fruits`
- `Home_Inventory`

The popups use AppDaemon-published section sensors:

- `sensor.home_manager_food_inventory`
- `sensor.home_manager_vegetables_fruits`
- `sensor.home_manager_home_inventory`

## Example Service Calls

Add rice to the pantry:

```yaml
service: home_manager_agent.add_item
data:
  name: Basmati rice
  category: food
  location: pantry
  quantity: 2
  unit: kg
  bought_on: "2026-05-20"
  expiry_date: "2027-05-20"
  low_stock_threshold: 0.5
  tags:
    - staple
```

Add tomatoes:

```yaml
service: home_manager_agent.add_item
data:
  name: Tomatoes
  category: vegetables
  location: fridge
  quantity: 6
  unit: pcs
  bought_on: "2026-05-20"
  expiry_date: "2026-05-25"
  low_stock_threshold: 2
```

Use one soap:

```yaml
service: home_manager_agent.consume_item
data:
  name: Hand soap
  amount: 1
```

Move soap to the bathroom:

```yaml
service: home_manager_agent.move_item
data:
  name: Hand soap
  location: bathroom
```

Delete an item:

```yaml
service: home_manager_agent.remove_item
data:
  name: Hand soap
```

Ask for a filtered list:

```yaml
service: home_manager_agent.list_items
data:
  category: vegetables
```

Ask for items in one location:

```yaml
service: home_manager_agent.list_items
data:
  location: fridge
```

Trigger a daily check manually:

```yaml
service: home_manager_agent.daily_check
```

## Voice Assistant Friendly Usage

Once you expose scripts or automations around these services, you can create voice flows such as:

- "Add milk, two liters, expires next Friday."
- "What vegetables do we have?"
- "What is expiring this week?"
- "Remove tomatoes."
- "What should I buy?"

The current integration is the reliable inventory brain. The AppDaemon app is the first agent layer. Natural-language parsing can be connected on top with Home Assistant Assist, automations, Telegram, webhooks, or an LLM conversation agent.

## Alexa Control

I added Alexa-friendly script examples at [examples/alexa-scripts.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/alexa-scripts.yaml).

Add those scripts to Home Assistant, then expose them to Alexa through your existing Alexa integration. The scripts call the AppDaemon agent using `home_manager_agent_command` events.

Useful scripts:

- `Inventory Check`
- `Inventory Shopping Suggestions`
- `Food Inventory`
- `Available Vegetables`
- `Available Fruits`
- `Home Inventory`
- `Cleaning Inventory`
- `Expiring Items`
- `Low Stock Items`
- `Fridge Inventory`
- `Basement Storage Inventory`
- `Bathroom Inventory`

With direct Alexa script exposure, commands are usually phrased like:

- "Alexa, turn on Inventory Check."
- "Alexa, turn on Food Inventory."
- "Alexa, turn on Low Stock Items."

For nicer phrases, create Alexa routines such as:

- "Alexa, ask home manager what is expiring."
- "Alexa, ask home manager what vegetables are available."
- "Alexa, ask home manager what should I buy."

Each routine should run the matching Home Assistant script.

Free-form item entry, such as "add two liters of milk expiring Friday", needs a custom Alexa skill or a Home Assistant Assist/LLM bridge because normal Alexa-exposed scripts do not pass arbitrary spoken item names, quantities, and dates into Home Assistant reliably.

For Home Assistant UI or dashboard forms, use [examples/inventory-location-management-scripts.yaml](/C:/Workspace/Inventory_Agent/Inventory_Agent/examples/inventory-location-management-scripts.yaml). It includes field-based scripts for adding, deleting, moving, consuming, and listing inventory by location.

## Suggested Next Layer

For a true conversational agent, connect these services to Home Assistant Assist or an LLM conversation agent. The integration is intentionally service-first so natural-language commands can become structured calls like:

```yaml
service: home_manager_agent.add_item
data:
  name: "{{ item_name }}"
  category: "{{ category }}"
  quantity: "{{ quantity }}"
  unit: "{{ unit }}"
  expiry_date: "{{ expiry_date }}"
```

That keeps the stored household data reliable even when the conversation layer changes later.

## Development

Pure inventory behavior is covered by local tests that do not require Home Assistant:

```powershell
python -m pytest tests
```

Syntax check:

```powershell
python -m compileall custom_components tests
```
