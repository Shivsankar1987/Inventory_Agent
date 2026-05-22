# AppDaemon Home Manager Agents

This folder contains the AppDaemon behavior layer for the Home Manager Agent.

The Home Assistant custom integration is the inventory brain:

- owns the MariaDB table
- validates item fields
- exposes Home Assistant services and sensors

The AppDaemon app is the agent layer:

- runs the daily manager routine
- sends friendly reports and alerts
- reads MariaDB for rich summaries
- listens for command events from automations, webhooks, Assist, Telegram, dashboards, or scripts

## Install

Copy:

```text
appdaemon/apps/home_manager_agent.py
```

to your AppDaemon `apps` folder.

Then merge this into your AppDaemon `apps.yaml`:

```yaml
home_manager_agent:
  module: home_manager_agent
  class: HomeManagerAgent
  expiry_warning_days: 7
  daily_check_time: "08:00:00"
  cache_seconds: 60
  max_items_in_message: 12
  call_integration_daily_check: false
  enable_dashboard_sensors: true
  refresh_dashboard_on_start: true
  dashboard_min_refresh_seconds: 30
  watch_summary_sensors: false
  notify_service:
    - notify.mobile_app_shivphone
    - notify.mobile_app_saiphone
  database:
    host: core-mariadb
    port: 3306
    username: inventory_user
    password: !secret inventory_db_password
    name: inventory_db
  llm:
    provider: openai
    api_key: !secret openai_api_key
    model: gpt-4o-mini
    timeout: 30
  alexa_endpoint: home_manager_alexa
  alexa_shared_secret: !secret home_manager_alexa_secret
  dashboard_sections:
    food_inventory:
      entity: sensor.home_manager_food_inventory
      name: Food_Inventory
      icon: mdi:food-apple
      categories:
        - food
    vegetables_fruits:
      entity: sensor.home_manager_vegetables_fruits
      name: Available Vegetables and Fruits
      icon: mdi:fruit-cherries
      categories:
        - vegetables
        - fruits
    home_inventory:
      entity: sensor.home_manager_home_inventory
      name: Home_Inventory
      icon: mdi:home-variant
      categories:
        - home
        - household
        - cleaning
        - soap
        - detergent
```

The AppDaemon add-on also needs `PyMySQL`. Add this to the AppDaemon add-on configuration:

```yaml
python_packages:
  - PyMySQL==1.1.1
```

Restart AppDaemon after copying the app and updating config.

Add your cloud LLM API key to `secrets.yaml`:

```yaml
openai_api_key: your_api_key_here
home_manager_alexa_secret: make_a_long_random_secret_here
```

The Alexa/Lambda bridge can call:

```text
POST https://YOUR_PUBLIC_APPDAEMON_URL/api/appdaemon/home_manager_alexa
```

with JSON:

```json
{
  "secret": "make_a_long_random_secret_here",
  "text": "what can I find in my fridge"
}
```

The endpoint returns:

```json
{
  "speech": "Milk: 2 liter in fridge, expires 2026-05-28"
}
```

The app publishes these section sensors for dashboards:

- `sensor.home_manager_food_inventory`
- `sensor.home_manager_vegetables_fruits`
- `sensor.home_manager_home_inventory`

## Low Resource Behavior

Recommended settings for a low-end PC:

```yaml
cache_seconds: 60
max_items_in_message: 12
call_integration_daily_check: false
enable_dashboard_sensors: true
refresh_dashboard_on_start: true
dashboard_min_refresh_seconds: 30
watch_summary_sensors: false
```

The app does not poll continuously. It reads MariaDB when it needs to answer a command, refresh dashboard section sensors, send an alert, or run the daily check. Dashboard section sensors are written only when their content changes, and optional summary sensor watchers stay disabled unless `watch_summary_sensors` is set to `true`. Natural-language LLM calls happen only when `home_manager_agent_text_command` is fired.

## Command Event API

The agent listens for:

```yaml
event_type: home_manager_agent_command
```

For natural language, it listens for:

```yaml
event_type: home_manager_agent_text_command
```

It fires responses as:

```yaml
event_type: home_manager_agent_response
```

and daily reports as:

```yaml
event_type: home_manager_agent_daily_report
```

Natural-language command:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: Add 2 liters of milk to the fridge, expires next Friday
```

Natural-language delete and move commands execute immediately.

## Examples

Ask the agent for a check:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: check
```

List vegetables:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: list
    category: vegetables
```

List items expiring in the next 3 days:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: list
    expires_within_days: 3
```

Ask for shopping suggestions:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: shopping_suggestions
```

Add an item through the agent:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: add
    name: Milk
    category: food
    location: fridge
    quantity: 2
    unit: liter
    bought_on: "2026-05-21"
    expiry_date: "2026-05-28"
    low_stock_threshold: 1
```

Consume an item:

```yaml
service: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: consume
    name: Milk
    amount: 1
```
