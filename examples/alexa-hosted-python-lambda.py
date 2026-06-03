import json
import urllib.error
import urllib.request

import ask_sdk_core.utils as ask_utils
from ask_sdk_core.dispatch_components import AbstractRequestHandler
from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_model.ui import SimpleCard


APPDAEMON_URL = "https://home-manager.cnwin.uk/api/appdaemon/home_manager_alexa"
APPDAEMON_SECRET = "AEPSgPTAlexaIntegration!1234"
MAX_SPEECH_CHARS = 700
MAX_CARD_CHARS = 7500


def call_home_manager(text):
    payload = {
        "secret": APPDAEMON_SECRET,
        "text": text,
    }
    request = urllib.request.Request(
        APPDAEMON_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "HomeManagerAlexaSkill/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read().decode("utf-8")
            data = json.loads(body)
            speech = data.get("speech") or "Home Manager completed the request."
            return {
                "speech": safe_speech(speech),
                "card_title": safe_card_title(data.get("card_title") or "Home Manager"),
                "card_text": safe_card_text(data.get("card_text") or speech),
            }
    except urllib.error.HTTPError as err:
        return {
            "speech": f"Home Manager returned an error: {err.code}.",
            "card_title": "Home Manager Error",
            "card_text": f"Home Manager returned HTTP {err.code}.",
        }
    except Exception:
        return {
            "speech": "I could not reach Home Manager right now.",
            "card_title": "Home Manager Error",
            "card_text": "Could not reach Home Manager.",
        }


def slot_value(handler_input, slot_name):
    slots = handler_input.request_envelope.request.intent.slots or {}
    slot = slots.get(slot_name)
    return slot.value.strip() if slot and slot.value else ""


def safe_speech(value):
    text = " ".join(str(value or "").replace("\n", " ").split())
    if not text:
        return "Home Manager completed the request."
    if text.lstrip().startswith(("{", "[")):
        return "Debug details are shown in the Alexa card."
    if len(text) > MAX_SPEECH_CHARS:
        return text[:MAX_SPEECH_CHARS].rsplit(" ", 1)[0] + ". More details are shown in the Alexa card."
    return text


def safe_card_title(value):
    text = " ".join(str(value or "Home Manager").split())
    return text[:120] or "Home Manager"


def safe_card_text(value):
    text = str(value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_CARD_CHARS:
        return text[:MAX_CARD_CHARS] + "\n\n...truncated for Alexa card display."
    return text


def respond(handler_input, result):
    return (
        handler_input.response_builder
        .speak(safe_speech(result.get("speech")))
        .set_card(SimpleCard(
            safe_card_title(result.get("card_title")),
            safe_card_text(result.get("card_text")),
        ))
        .response
    )


class LaunchRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        speak_output = "Home Manager is ready. What would you like to know?"
        return (
            handler_input.response_builder
            .speak(speak_output)
            .ask("You can ask what is in the fridge, or what should I buy.")
            .set_card(SimpleCard("Home Manager", "Try: what is in the fridge, or what should I buy."))
            .response
        )


class HomeManagerCommandIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("HomeManagerCommandIntent")(handler_input)

    def handle(self, handler_input):
        command = slot_value(handler_input, "command")

        if not command:
            result = {
                "speech": "I did not hear a Home Manager command.",
                "card_title": "Home Manager",
                "card_text": "No command was received.",
            }
        else:
            result = call_home_manager(command)

        return respond(handler_input, result)


class RemoveItemIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("RemoveItemIntent")(handler_input)

    def handle(self, handler_input):
        item = slot_value(handler_input, "item")
        if not item:
            result = {
                "speech": "I did not hear which item to remove.",
                "card_title": "Home Manager",
                "card_text": "No item was received for removal.",
            }
        else:
            result = call_home_manager(f"remove {item}")
        return respond(handler_input, result)


class AddItemIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("AddItemIntent")(handler_input)

    def handle(self, handler_input):
        item = slot_value(handler_input, "item")
        if not item:
            result = {
                "speech": "I did not hear which item to add.",
                "card_title": "Home Manager",
                "card_text": "No item was received for adding.",
            }
        else:
            result = call_home_manager(f"add {item}")
        return respond(handler_input, result)


class HelpIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return ask_utils.is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        speak_output = "You can say, what is in the fridge, what should I buy, or add milk to the fridge."
        return (
            handler_input.response_builder
            .speak(speak_output)
            .ask(speak_output)
            .set_card(SimpleCard("Home Manager Help", speak_output))
            .response
        )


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
sb.add_request_handler(RemoveItemIntentHandler())
sb.add_request_handler(AddItemIntentHandler())
sb.add_request_handler(HomeManagerCommandIntentHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(FallbackIntentHandler())

lambda_handler = sb.lambda_handler()
