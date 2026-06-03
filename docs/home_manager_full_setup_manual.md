# Home Manager Agent Complete Setup Manual

Version: 2026-05-22

This manual explains how to rebuild the complete Home Manager Agent setup from zero.
It is written for a beginner. Follow the steps in order and do not skip the checks.

The setup includes:

- Home Assistant custom integration
- MariaDB database storage
- AppDaemon agent
- Bubble Card dashboard popups
- OpenAI cloud LLM natural-language parsing
- Cloudflare Tunnel public endpoint
- Alexa custom skill
- Multiple-item add/delete through natural language
- Optional purchase price, purchase store, and purchase currency fields
- Echo Show/Alexa app card display using Alexa Simple Cards
- Excel/CSV bulk import using normal Home Assistant services
- Testing, troubleshooting, and low-CPU settings

## 1. Big Picture

The Home Manager has three layers:

1. Home Assistant integration: the inventory brain and database services.
2. AppDaemon agent: daily checks, natural language, dashboard sensors, notifications, and Alexa endpoint.
3. External voice access: Cloudflare exposes only the AppDaemon endpoint, and Alexa calls it.

```mermaid
flowchart TD
    A["You speak or use HA UI"] --> B{"Command type"}
    B -->|"HA action / dashboard"| C["Home Assistant custom integration"]
    B -->|"Natural language / Alexa"| D["AppDaemon Home Manager Agent"]
    D -->|"LLM parse when needed"| E["OpenAI API"]
    D -->|"Calls HA service"| C
    C -->|"Read / write"| F["MariaDB inventory_db"]
    D -->|"Creates section sensors"| G["Bubble Card dashboard"]
    D -->|"Sends alerts"| H["Mobile notifications"]
    I["Alexa skill"] -->|"HTTPS POST"| J["Cloudflare Tunnel"]
    J -->|"Routes to AppDaemon :5050"| D
```

Text version:

```text
User / Alexa / Dashboard
        |
        v
Home Manager Agent in AppDaemon
        |
        +--> OpenAI only for natural-language parsing
        |
        +--> Home Assistant services
                |
                v
             MariaDB
        |
        +--> Bubble Card sensors and phone notifications
```

## 2. Files You Need From GitHub

Repository:

```text
https://github.com/Shivsankar1987/Inventory_Agent
```

Important folders:

```text
custom_components/home_manager_agent/
appdaemon/apps/home_manager_agent.py
appdaemon/apps/apps.yaml
examples/
docs/
```

## 3. Required Add-ons and Integrations

Install these first in Home Assistant:

1. MariaDB add-on
2. AppDaemon add-on
3. Studio Code Server or File Editor add-on
4. HACS
5. Bubble Card through HACS
6. Cloudflared add-on
7. Tailscale is optional. We chose Cloudflare for Alexa public HTTPS.
8. Alexa integration or Alexa Developer Console account

You also need:

- A Cloudflare account.
- A domain connected to Cloudflare. In your setup this was `cnwin.uk`.
- An OpenAI API key for natural language.
- Your notify services:

```text
notify.mobile_app_shivphone
notify.mobile_app_saiphone
```

## 4. MariaDB Setup

Open the MariaDB add-on configuration and use:

```yaml
databases:
  - inventory_db
logins:
  - username: inventory_user
    password: ShivHomeInventory
rights:
  - username: inventory_user
    database: inventory_db
```

Save and restart the MariaDB add-on.

Important: the password above is your current example. For long-term security, change it later and update `secrets.yaml`.

## 5. Home Assistant Secrets

Open:

```text
/config/secrets.yaml
```

Add:

```yaml
inventory_db_password: ShivHomeInventory
openai_api_key: YOUR_OPENAI_API_KEY_HERE
home_manager_alexa_secret: AEPSgPTAlexaIntegration!1234
```

Replace `YOUR_OPENAI_API_KEY_HERE` with your real OpenAI key.

Important: the Alexa secret is already known from testing. Rotate it later if you publish this repository publicly.

## 6. Install the Home Assistant Custom Integration

Copy this folder from the repository:

```text
custom_components/home_manager_agent
```

into Home Assistant:

```text
/config/custom_components/home_manager_agent
```

The final structure must look like:

```text
/config/custom_components/home_manager_agent/__init__.py
/config/custom_components/home_manager_agent/manifest.json
/config/custom_components/home_manager_agent/model.py
/config/custom_components/home_manager_agent/sensor.py
/config/custom_components/home_manager_agent/services.yaml
/config/custom_components/home_manager_agent/store.py
/config/custom_components/home_manager_agent/strings.json
```

## 7. Add Home Assistant Configuration

Open:

```text
/config/configuration.yaml
```

Add:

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

Why `enable_daily_check: false`?

Because AppDaemon will run the daily check. This avoids duplicate checks and duplicate notifications.

## 8. Restart Home Assistant

Go to:

```text
Developer tools -> YAML
```

Click:

```text
Check configuration
```

If it passes, restart Home Assistant.

After restart, go to:

```text
Developer tools -> Actions
```

Search:

```text
home_manager
```

You should see actions such as:

- Add item
- Consume item
- Daily check
- List items
- Move item
- Remove item
- Shopping suggestions
- Update item

## 9. Test the Custom Integration

In:

```text
Developer tools -> Actions
```

Choose:

```text
home_manager_agent.add_item
```

Use YAML mode:

```yaml
action: home_manager_agent.add_item
data:
  name: Milk
  category: food
  location: fridge
  quantity: 2
  unit: liter
  bought_on: "2026-05-21"
  expiry_date: "2026-05-28"
  low_stock_threshold: 1
```

Click:

```text
Perform action
```

Then test list:

```yaml
action: home_manager_agent.list_items
data:
  location: fridge
```

## 10. Useful SQL Queries

Open MariaDB terminal or phpMyAdmin if installed.

Use database:

```sql
USE inventory_db;
```

Show all inventory:

```sql
SELECT item_id, name, category, location, quantity, unit, bought_on,
       purchase_price, purchase_store, purchase_currency,
       expiry_date, low_stock_threshold, notes, tags, updated_at
FROM inventory_items
ORDER BY category, location, name;
```

Show fridge:

```sql
SELECT name, quantity, unit, expiry_date
FROM inventory_items
WHERE location = 'fridge'
ORDER BY expiry_date, name;
```

Show expiring soon:

```sql
SELECT name, location, quantity, unit, expiry_date
FROM inventory_items
WHERE expiry_date IS NOT NULL
  AND expiry_date <= DATE_ADD(CURDATE(), INTERVAL 7 DAY)
ORDER BY expiry_date;
```

Show low stock:

```sql
SELECT name, location, quantity, unit, low_stock_threshold
FROM inventory_items
WHERE low_stock_threshold IS NOT NULL
  AND quantity <= low_stock_threshold
ORDER BY category, name;
```

Rename older location values if needed:

```sql
UPDATE inventory_items SET location = 'basement' WHERE location = 'basement storage';
UPDATE inventory_items SET location = 'medicine' WHERE location = 'medicine cabinet';
```

Reset table if you need a clean start:

```sql
USE inventory_db;
DROP TABLE IF EXISTS inventory_items;
```

Then restart Home Assistant. The table will be recreated automatically.

## 11. Install and Configure AppDaemon

Install the AppDaemon add-on from Home Assistant add-on store.

Open:

```text
Settings -> Add-ons -> AppDaemon -> Configuration
```

Add Python package:

```yaml
system_packages: []
python_packages:
  - PyMySQL==1.1.1
init_commands: []
```

Save.

## 12. Find the Correct AppDaemon Folder

For the AppDaemon add-on, the correct folder is usually:

```text
/addon_configs/a0d7b954_appdaemon/apps
```

In your case, this was the correct folder.

Do not use `/config/apps` unless your AppDaemon log says it is using that folder.

The AppDaemon log line should show:

```text
Using /config/apps as app_dir
```

Inside the add-on container, `/config/apps` maps to:

```text
/addon_configs/a0d7b954_appdaemon/apps
```

## 13. Copy the AppDaemon Agent

Copy:

```text
appdaemon/apps/home_manager_agent.py
```

to:

```text
/addon_configs/a0d7b954_appdaemon/apps/home_manager_agent.py
```

## 14. Create AppDaemon apps.yaml

Open:

```text
/addon_configs/a0d7b954_appdaemon/apps/apps.yaml
```

Paste:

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

## 15. Restart AppDaemon

Go to:

```text
Settings -> Add-ons -> AppDaemon
```

Click:

```text
Restart
```

Open logs.

Good logs:

```text
Starting apps: ['home_manager_agent']
Calling initialize() for home_manager_agent
Home Manager AppDaemon agent is ready
```

If it still says:

```text
Starting apps: ['hello_world']
```

then your files are in the wrong AppDaemon folder or the old `apps.yaml` is still being used.

## 16. Test AppDaemon Command Event

Go to:

```text
Developer tools -> Actions
```

Search:

```text
homeassistant.fire_event
```

If you do not see `fire_event` in the dropdown, switch the action editor to YAML mode and paste:

```yaml
action: homeassistant.fire_event
data:
  event_type: home_manager_agent_command
  event_data:
    action: list
    location: fridge
```

Run it.

You should receive a notification on:

```text
notify.mobile_app_shivphone
notify.mobile_app_saiphone
```

## 17. Test Natural Language

Use:

```yaml
action: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: "what is in the fridge"
```

Expected result:

```text
milk: 2 liters in fridge, expires 2026-05-28
```

For adding:

```yaml
action: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: "add 6 tomatoes to the fridge, expires in 5 days"
```

For adding multiple items:

```yaml
action: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: "add milk, tomatoes, and hand soap"
```

For deleting multiple items:

```yaml
action: homeassistant.fire_event
data:
  event_type: home_manager_agent_text_command
  event_data:
    text: "delete milk and tomatoes"
```

If you do not say the quantity, unit, location, category, purchase date, price, store, or expiry date, the agent stores those fields as unknown. It should not invent values.

Important:

The LLM is called only when natural-language text commands are fired. Daily checks and dashboard popups do not continuously call the LLM.

## 18. Bubble Card Dashboard Setup

Install Bubble Card from HACS if not already installed.

The agent creates these sensors:

```text
sensor.home_manager_food_inventory
sensor.home_manager_vegetables_fruits
sensor.home_manager_home_inventory
```

If your editor warns that these entities do not exist, restart AppDaemon and wait until the log says:

```text
Home Manager AppDaemon agent is ready
```

Then reload the dashboard editor.

Use the example:

```text
examples/bubble-card-inventory-popups.yaml
```

The popup sections are:

- Food_Inventory
- Available Vegetables and Fruits
- Home_Inventory

If the sensors show zero, add test inventory first.

## 19. Create Home Assistant Scripts for Alexa and Dashboard

Open:

```text
/config/scripts.yaml
```

Use:

```text
examples/combined-scripts.yaml
```

Copy all scripts into one `scripts.yaml`.

Restart Home Assistant or reload scripts:

```text
Developer tools -> YAML -> YAML configuration reloading -> Scripts
```

Useful scripts include:

- Inventory Check
- Inventory Shopping Suggestions
- Food Inventory
- Available Vegetables
- Available Fruits
- Home Inventory
- Cleaning Inventory
- Expiring Items
- Low Stock Items
- Fridge Inventory
- Basement Storage Inventory
- Bathroom Inventory

The recommended simple location names are:

```text
fridge
freezer
pantry
basement
bathroom
laundry
kitchen
medicine
```

The database still allows custom locations, but these names work best in dropdowns and voice commands.

## 19A. Bulk Export and Import With Excel

The recommended method is the built-in Home Assistant GUI.

Open this URL while you are logged into Home Assistant:

```text
http://homeassistant.local:8123/api/home_manager_agent/bulk
```

You will see two sections:

- Download database
- Upload edited Excel

Click `Download Excel` to export all current MariaDB inventory rows.

Edit the downloaded `home_manager_inventory.xlsx` file in Excel.

Upload the edited file on the same page.

If you want the database to exactly match the spreadsheet, tick:

```text
Replace database with this sheet
```

That option also deletes database items that are missing from the uploaded spreadsheet.

Supported operations:

```text
add
update
delete
remove
```

Columns:

```text
operation
name
item_type
category
location
quantity
unit
bought_on
days_since_bought
purchase_price
purchase_store
purchase_currency
expiry_date
low_stock_threshold
notes
tags
item_id
updated_at
```

Rules:

- Leave unknown fields blank.
- Use `tags` as comma-separated text, for example `dairy,weekly`.
- Use dates as `YYYY-MM-DD`.
- For delete/remove, only `operation` and `name` are needed.
- `days_since_bought`, `item_id`, and `updated_at` are system/reference fields.
- The older command-line helper scripts in `examples/` still exist, but the GUI is easier and does not need a long-lived access token.

Editable fields are:

```text
name
item_type
category
location
quantity
unit
bought_on
purchase_price
purchase_store
purchase_currency
expiry_date
low_stock_threshold
notes
tags
```

## 19B. Produce and Leftover Rules

Vegetables and fruits:

- If `category` is `vegetables` or `fruits`, Home Manager treats it as produce.
- If `bought_on` is missing, Home Manager uses today's date.
- If `expiry_date` is missing, Home Manager sets it to 7 days after `bought_on`.
- If fresh produce is added while an old item with the same name still exists, Home Manager renames the old item, for example `Tomatoes` becomes `old Tomatoes`, and keeps the new purchase as `Tomatoes`.
- Quantity can be reduced by weight or percentage.
- Example phrases:

```text
ask home manager to run reduce tomatoes by 50 percent
ask home manager to run reduce tomatoes by 250 grams
ask home manager to run reduce tomatoes to 500 grams
ask home manager to run reduce apples to 1 kg
```

- `grams` and `kg` are converted to the item's stored unit when possible.
- `days_since_bought` is stored in MariaDB and refreshed during the daily AppDaemon check.
- The daily report lists produce that is 7 or more days old.

Leftovers:

- Say or enter names like `leftover rice` or `left over rice`.
- Home Manager sets `item_type` to `leftover`, `category` to `leftovers`, and adds the `leftover` tag.
- If `bought_on` is missing, Home Manager uses today's date.
- If `expiry_date` is missing, Home Manager sets it to 2 days after `bought_on`.
- Duplicate leftovers are allowed.
- Ask `list leftover food in fridge` to get the leftover list with age in days.

## 20. Why We Need Cloudflare for Alexa

Alexa custom skills need a public HTTPS endpoint.

Home Assistant and AppDaemon run inside your home network. Alexa cannot call them directly.

Cloudflare Tunnel gives:

- HTTPS
- no router port forwarding
- no public IP needed
- stable domain such as `https://home-manager.cnwin.uk`

## 21. Install Cloudflared Add-on

In Home Assistant:

```text
Settings -> Add-ons -> Add-on Store
```

If Cloudflared is not visible, add the add-on repository from the Cloudflared add-on documentation.

Install:

```text
Cloudflared
```

Start the add-on after configuration.

## 22. Create Cloudflare Tunnel Token

In Cloudflare dashboard:

```text
Zero Trust -> Networks -> Tunnels
```

Create a tunnel.

Choose:

```text
Cloudflared
```

Cloudflare gives a tunnel token.

Copy the token.

## 23. Configure Cloudflared Add-on

In Home Assistant:

```text
Settings -> Add-ons -> Cloudflared -> Configuration
```

Enable:

```text
Show unused optional configuration options
```

Find:

```text
Cloudflare Tunnel Token
```

Paste the token.

Save.

Start or restart the Cloudflared add-on.

Good log lines:

```text
Using Cloudflare Remote Management Tunnel
Connecting Cloudflare Tunnel...
Registered tunnel connection
```

## 24. Add Cloudflare Published Application Route

In Cloudflare Zero Trust, open the tunnel.

Add a published application route.

Use these values:

```text
Subdomain: home-manager
Domain: cnwin.uk
Full hostname: home-manager.cnwin.uk
Path: leave empty
Service URL: http://a0d7b954-appdaemon:5050
```

Click:

```text
Add route
```

Important:

Use `http://a0d7b954-appdaemon:5050`, not HTTPS, for the internal service URL.

Cloudflare gives public HTTPS outside. Internally it talks HTTP to AppDaemon.

## 25. Test the Cloudflare Endpoint

Open browser:

```text
https://home-manager.cnwin.uk/api/appdaemon/home_manager_alexa
```

If the endpoint is reachable, you may see:

```json
{"speech": "I did not receive a Home Manager command."}
```

If AppDaemon secret protection is enabled, you may see authorization failure. That is also good because it means the endpoint is reachable.

Test with POST from a terminal:

```bash
curl -X POST "https://home-manager.cnwin.uk/api/appdaemon/home_manager_alexa" \
  -H "Content-Type: application/json" \
  -d '{"secret":"AEPSgPTAlexaIntegration!1234","text":"what is in the fridge"}'
```

Expected:

```json
{"speech":"milk: 2 liters in fridge, expires 2026-05-28"}
```

## 26. Create the Alexa Skill

Go to:

```text
https://developer.amazon.com/alexa/console/ask
```

Click:

```text
Create Skill
```

Use:

```text
Skill name: home manager
Primary locale: English (US)
```

When choosing type:

```text
Experience type: Other
Model: Custom
Hosting: Alexa-hosted (Python)
Hosting region: EU (Ireland) or closest available region
Template: Start from Scratch
```

Do not choose Smart Home model. Smart Home model is for lights, plugs, thermostats, and fixed devices. We need a Custom model because we need free language like inventory questions.

## 27. Invocation Name

Open:

```text
Build -> Invocation
```

Choose a simple invocation name.

Recommended:

```text
home manager
```

You can say:

```text
Alexa, ask home manager what is in the fridge
```

Single-word names can be unreliable. Alexa may reserve or misunderstand words like `manager` or `jarvis`.

## 28. Create Alexa Intent

Open:

```text
Build -> Interaction Model -> Intents
```

Create custom intent:

```text
HomeManagerCommandIntent
```

Add slot:

```text
Name: command
Slot type: AMAZON.SearchQuery
```

## 29. Alexa Sample Utterances

Add these sample utterances:

```text
{command}
ask {command}
tell me {command}
please {command}
can you {command}
add {command}
delete {command}
remove {command}
check {command}
list {command}
show {command}
find {command}
what is {command}
what do i have {command}
what can i find {command}
what should i buy
check inventory
check fridge
check low stock
check expiring items
where is the {command}
when did i buy {command}
how many {command}
details of {command}
where did i buy {command}
what is the price of {command}
```

Note:

Alexa sometimes removes words like `add` from the SearchQuery slot. That is why some add commands may behave like list commands. Later we can improve this by creating separate intents for add, remove, list, and check.

## 30. Build the Alexa Model

Click:

```text
Build Model
```

Wait until it succeeds.

If it fails, check:

- slot name is exactly `command`
- slot type is exactly `AMAZON.SearchQuery`
- sample utterances use `{command}` with curly braces
- invocation name is valid

## 31. Alexa Hosted Python Code

Open:

```text
Code
```

If you cannot find the Code tab, check the top navigation in Alexa Developer Console. It is beside Build and Test for Alexa-hosted skills.

Replace the default Python code with:

```python
import json
import urllib.request
import urllib.error

import ask_sdk_core.utils as ask_utils
from ask_sdk_core.dispatch_components import AbstractRequestHandler
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_model import Response


APPDAEMON_URL = "https://home-manager.cnwin.uk/api/appdaemon/home_manager_alexa"
APPDAEMON_SECRET = "AEPSgPTAlexaIntegration!1234"


def call_home_manager(text):
    payload = {
        "secret": APPDAEMON_SECRET,
        "text": text,
    }

    request = urllib.request.Request(
        APPDAEMON_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read().decode("utf-8")
            data = json.loads(body)
            return data.get("speech") or "Home Manager completed the request."
    except urllib.error.HTTPError as err:
        return f"Home Manager returned an error: {err.code}."
    except Exception:
        return "I could not reach Home Manager right now."


class LaunchRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        speak_output = "Home Manager is ready. What would you like to know?"
        return (
            handler_input.response_builder
            .speak(speak_output)
            .ask("You can ask what is in the fridge, or what should I buy.")
            .response
        )


class HomeManagerCommandIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("HomeManagerCommandIntent")(handler_input)

    def handle(self, handler_input):
        slots = handler_input.request_envelope.request.intent.slots or {}
        command_slot = slots.get("command")
        command = command_slot.value if command_slot and command_slot.value else ""

        if not command:
            speak_output = "I did not hear a Home Manager command."
        else:
            speak_output = call_home_manager(command)

        return handler_input.response_builder.speak(speak_output).response


class HelpIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        speak_output = "You can say, what is in the fridge, what should I buy, or add milk to the fridge."
        return handler_input.response_builder.speak(speak_output).ask(speak_output).response


class CancelOrStopIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return (
            ask_utils.is_intent_name("AMAZON.CancelIntent")(handler_input)
            or ask_utils.is_intent_name("AMAZON.StopIntent")(handler_input)
        )

    def handle(self, handler_input):
        return handler_input.response_builder.speak("Okay.").response


class FallbackIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        speak_output = "I did not understand. Try asking what is in the fridge."
        return handler_input.response_builder.speak(speak_output).ask(speak_output).response


sb = SkillBuilder()

sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(HomeManagerCommandIntentHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(FallbackIntentHandler())

lambda_handler = sb.lambda_handler()
```

For Echo Show or Alexa app card display, use the updated example file from the repository:

```text
examples/alexa-hosted-python-lambda.py
```

That version uses Alexa Simple Cards. Alexa will still speak the answer, but screen devices can also show the same text. For richer layouts with tables and larger visual sections, use Alexa Presentation Language (APL) later.

Click:

```text
Save
Deploy
```

Wait for deployment to complete.

## 32. Test Alexa in Developer Console

Open:

```text
Test
```

Enable testing:

```text
Development
```

Try:

```text
ask home manager what is in the fridge
```

Expected:

```text
milk: 2 liters in fridge, expires 2026-05-28
```

Try:

```text
ask home manager what should i buy
```

If you get:

```text
Home Manager returned an error: 403
```

then check:

- the Cloudflare route points to `http://a0d7b954-appdaemon:5050`
- the public URL is correct
- the secret in Alexa code matches `home_manager_alexa_secret`
- AppDaemon is running

If you get:

```text
I did not understand. Try asking what is in the fridge.
```

then Alexa sent the request to FallbackIntent. Rebuild the model and try a phrase that includes the invocation name:

```text
ask home manager what is in the fridge
```

## 33. Test Alexa on Phone or Echo

Use:

```text
Alexa, ask home manager what is in the fridge
```

If Alexa says:

```text
I am not sure how to help you with that
```

check:

1. The skill is in Development testing mode.
2. The same Amazon account is used on your Alexa device and Alexa Developer Console.
3. The invocation name is exactly what you speak.
4. The skill language is English (US), and your Alexa device/app is also using English (US).
5. The model was rebuilt after changing utterances.
6. The code was deployed after changing Python.

## 34. Daily Operation

Every day at:

```text
08:00:00
```

AppDaemon runs the daily check.

It checks:

- total tracked items
- expired items
- items expiring within 7 days
- low-stock items
- shopping suggestions

It sends notification to:

```text
notify.mobile_app_shivphone
notify.mobile_app_saiphone
```

It also updates Bubble Card dashboard sensors.

## 35. Low CPU Settings

Recommended low-end PC settings:

```yaml
cache_seconds: 60
max_items_in_message: 12
call_integration_daily_check: false
enable_dashboard_sensors: true
refresh_dashboard_on_start: true
dashboard_min_refresh_seconds: 30
watch_summary_sensors: false
```

What they do:

- No constant polling.
- No always-running LLM.
- No duplicate Home Assistant daily check.
- Database reads are cached for 60 seconds.
- Dashboard sensors update only when content changes.
- Optional summary watchers are disabled.

If CPU is still high:

1. Watch Home Assistant add-on CPU usage.
2. Stop Cloudflared for 5 minutes.
3. If CPU drops, Cloudflared tunnel is the source.
4. If CPU does not drop, restart Cloudflared and stop AppDaemon for 5 minutes.
5. If CPU drops, AppDaemon is the source.
6. If neither changes CPU, check MariaDB and Home Assistant Core.

## 36. Troubleshooting Checklist

### Integration not found

Error:

```text
Integration 'home_manager_agent' not found
```

Fix:

- folder must be `/config/custom_components/home_manager_agent`
- restart Home Assistant, not only reload YAML
- check `manifest.json` exists

### Unknown database column

Error:

```text
Unknown column item_id
```

Fix:

```sql
USE inventory_db;
DROP TABLE IF EXISTS inventory_items;
```

Restart Home Assistant.

### Actions not visible

Fix:

- restart Home Assistant
- search `home_manager`
- use Developer tools -> Actions, not old Services tab

### Date parse error

Use quoted dates:

```yaml
bought_on: "2026-05-21"
expiry_date: "2026-05-28"
```

### AppDaemon still starts hello_world

Fix:

- edit `/addon_configs/a0d7b954_appdaemon/apps/apps.yaml`
- delete or replace old `hello.py`
- restart AppDaemon

### No notification

Fix:

- test `notify.mobile_app_shivphone` directly
- use persistent notification fallback if needed
- check phone notification permission

### Cloudflare endpoint fails

Fix:

- service URL must be `http://a0d7b954-appdaemon:5050`
- public hostname must point to the tunnel
- Cloudflared logs must show registered connections
- AppDaemon logs must show running on port 5050

### Alexa fallback

Fix:

- rebuild interaction model
- deploy code
- use invocation phrase:

```text
Alexa, ask home manager what is in the fridge
```

## 37. Rebuild Order From Scratch

Use this order if everything is deleted:

1. Install MariaDB.
2. Create `inventory_db`, `inventory_user`, and password.
3. Add secrets.
4. Copy `custom_components/home_manager_agent`.
5. Add `home_manager_agent:` to `configuration.yaml`.
6. Restart Home Assistant.
7. Test `home_manager_agent.add_item`.
8. Install AppDaemon.
9. Add `PyMySQL==1.1.1`.
10. Copy `home_manager_agent.py` into AppDaemon apps folder.
11. Create AppDaemon `apps.yaml`.
12. Restart AppDaemon.
13. Test AppDaemon event command.
14. Add OpenAI API key.
15. Test natural language.
16. Add Bubble Card dashboard YAML.
17. Add scripts from `examples/combined-scripts.yaml`.
18. Install and configure Cloudflared.
19. Create Cloudflare route to AppDaemon port 5050.
20. Test public endpoint.
21. Create Alexa custom skill.
22. Add invocation name.
23. Add `HomeManagerCommandIntent`.
24. Add `command` slot as `AMAZON.SearchQuery`.
25. Add sample utterances.
26. Build model.
27. Add Alexa Python code.
28. Deploy skill.
29. Test in Alexa console.
30. Test on phone or Echo.

## 38. Security Notes

Do not expose MariaDB publicly.

Do not expose the normal Home Assistant UI only for Alexa unless you need it.

Keep the AppDaemon Alexa secret long and random.

If this repository is public, rotate:

- MariaDB password
- OpenAI API key
- Alexa shared secret
- Cloudflare tunnel token

## 39. What to Improve Later

Future improvements:

- Separate Alexa intents for add, remove, list, check, quantity, location, and expiry.
- Add schema fields for price and store.
- Add barcode scanning.
- Add dashboard form buttons.
- Add weekly shopping summary.
- Add database backup automation.

The current setup is already usable as a small home manager.
