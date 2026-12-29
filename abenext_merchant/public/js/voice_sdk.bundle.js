import { Device } from "@twilio/voice-sdk";
window.Twilio = Object.assign({}, window.Twilio || {}, { Device });
