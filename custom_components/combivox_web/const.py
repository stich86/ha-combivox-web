"""Constants for Combivox Amica Web integration."""

DOMAIN = "combivox_web"

# Configuration keys
CONF_IP_ADDRESS = "ip_address"
CONF_PORT = "port"
CONF_CODE = "code"
CONF_AREAS_AWAY = "areas_away"
CONF_AREAS_HOME = "areas_home"
CONF_AREAS_NIGHT = "areas_night"
CONF_AREAS_CUSTOM_BYPASS = "areas_custom_bypass"
CONF_AREAS_DISARM = "areas_disarm"
CONF_ARM_MODE_AWAY = "arm_mode_away"
CONF_ARM_MODE_HOME = "arm_mode_home"
CONF_ARM_MODE_NIGHT = "arm_mode_night"
CONF_ARM_MODE_CUSTOM_BYPASS = "arm_mode_custom_bypass"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_ENABLE_CUSTOM_BYPASS = "enable_custom_bypass"
# Command types (icon_type from labelComandi.xml) whose switches are shown as
# primary controls (no entity category). Empty = all commands stay "config".
CONF_COMMAND_TYPES_AS_CONTROLS = "command_types_as_controls"

# Macro mapping configuration
CONF_MACRO_AWAY = "macro_away"
CONF_MACRO_HOME = "macro_home"
CONF_MACRO_NIGHT = "macro_night"
CONF_MACRO_CUSTOM_BYPASS = "macro_custom_bypass"
CONF_MACRO_DISARM = "macro_disarm"

# Defaults
DEFAULT_SCAN_INTERVAL = 5

# Authentication permutations
# PERMMANUAL_LOGIN: Used for normal login (login.cgi/login2.cgi) with username "admin"
PERMMANUAL_LOGIN = [2, 7, 6, 1, 4, 5, 8, 3]
# PERMMANUAL_COMMAND: Used for reqProg.cgi commands with username "combivox"
PERMMANUAL_COMMAND = [7, 1, 6, 2, 8, 4, 3, 5]

# Backward compatibility alias
PERMMANUAL = PERMMANUAL_LOGIN

# Macro execution response code
MACRO_SUCCESS_CODE = 31  # 0x31 = success

# XML marker suffixes (valid suffixes after FFFFFF marker)
MARKER_SUFFIXES = ["0000", "0101", "F700" ,"0068"]

# Arm modes
ARM_MODE_NORMAL = "normal"
ARM_MODE_IMMEDIATE = "immediate"
ARM_MODE_FORCED = "forced"

# GSM Operator hex to name mapping (translatable)
GSM_OPERATOR_HEX_TO_NAME = {
    "00": "other",
    "01": "vodafone",
    "02": "tim",
    "03": "wind",
    "04": "combivox",
    "FF": "unknown"
}

# GSM Status hex to HA state mapping (translatable)
GSM_STATUS_HEX_TO_HA_STATE = {
    "01": "no_sim",
    "05": "no_sim",
    "04": "searching",
    "18": "4g",
    "10": "4g",
    "28": "3g",
    "20": "3g",
    "08": "2g",
    "00": "ok"
}

# Anomalies hex to HA state mapping (translatable) - 171st byte from <si> start (after FFFFFF marker)
ANOMALIES_HEX_TO_HA_STATE = {
    "00": "ok",
    "40": "gsm_trouble"
}

# XML endpoints
STATUS_URL = "/status9.xml"
JSCRIPT9_URL = "/jscript9.js"
LABELZONE_URL = "/labelZone16.xml"
LABELAREA_URL = "/labelAree.xml"
LOGIN_URL = "/login.cgi"
LOGIN2_URL = "/login2.cgi"
INSAREA_URL = "/insAree.xml"
NUMMACRO_URL = "/numMacro.xml"
EXECCHANGEIMP_URL = "/execChangeImp.xml"
EXECCMD_URL = "/execCmd.xml"
EXECDELMEM_URL = "/execDelMem.xml"
REQPROG_URL = "/reqProg.cgi"
NUMTROUBLE_URL = "/numTrouble.xml"
NUMMEMPROG_URL = "/numMemProg.xml"
LABELMEM_URL = "/labelMem.xml"
NUMCOMANDIPROG_URL = "/numComandiProg.xml"
LABELCOMANDI_URL = "/labelComandi.xml"
# Max command ids per labelComandi.xml request (same as the panel web UI):
# larger requests make the panel send a corrupted HTTP response
COMMAND_LABELS_CHUNK = 4
# Panel JS files that publish the <si> layout used by the web UI
JSCRIPT_URL = "/jscript.js"      # sN offsets (s17/s18 = command states)
JSCRIPT4_URL = "/jscript4.js"    # outN / outRfN (command counts)

# Thermostats ("clima"): panel web UI pages index.htm?id=43 (ambients list)
# and id=45 (one thermostat), see jscript43.js / jscript45.js
NUMAMBPROG_URL = "/numAmbProg.xml"        # c(2n) = ambient id, c(2n+1) = ambient type flags
LABELAMBIENTI_URL = "/labelAmbienti.xml"  # POST comandi=id;id;id;id; (max 4) -> HEX|HEX|...
REQCLIMA_URL = "/reqClima.cgi"            # ?id=43&req=255: all ambients; ?id=45&req=N: one
EXECCLIMA_URL = "/execClima.xml"          # POST nCmd=<thermostat>&idc=49&val=<setpoint*2>
EXECCLIMA_SUCCESS_BS = "0D"               # execClima <bs>: 0D = accepted (execCmd uses 05)
AMBIENT_TYPE_CLIMA = 1                    # ambient type bit0: thermostat can be controlled
AMBIENT_LABELS_CHUNK = 4                  # max ambient ids per labelAmbienti.xml request
CLIMA_SCAN_INTERVAL = 30                  # default seconds between thermostat polls
CONF_CLIMA_SCAN_INTERVAL = "clima_scan_interval"  # option: thermostat poll interval (s)
CLIMA_SCAN_INTERVAL_MIN = 10
CLIMA_SCAN_INTERVAL_MAX = 600
DATA_CLIMA_COORDINATOR = "clima_coordinator"      # hass.data key
CLIMA_MIN_TEMP = 5.0                      # web UI limits: 10..68 half degrees
CLIMA_MAX_TEMP = 34.0
CLIMA_TEMP_STEP = 0.5

# Thermostats: one device per ambient (named after it, linked to the panel)
# instead of entities of the panel device ("Combivox Alarm <ambient>").
# Changing it reloads the entry.
CONF_CLIMA_SEPARATE_DEVICES = "clima_separate_devices"   # option (bool)
DEFAULT_CLIMA_SEPARATE_DEVICES = False
DATA_CLIMA_SEPARATE_DEVICES = "clima_separate_devices"   # hass.data key

# execCmd.xml response: <bs>05</bs> = command accepted (any other value makes
# the panel web UI show "COMANDO NON ESEGUITO!")
EXECCMD_SUCCESS_BS = "05"

# After execCmd, wait for the panel to finish (status byte s3 back from 05)
# before the next command: poll every COMMAND_DONE_POLL s, at most
# COMMAND_DONE_TIMEOUT s; COMMAND_DONE_FALLBACK s when s3 is unknown
COMMAND_DONE_POLL = 0.5
COMMAND_DONE_TIMEOUT = 8
COMMAND_DONE_FALLBACK = 2

# Command type after "~" in labelComandi.xml: only selects the icon in the
# panel web UI (jscript4.js bCmds); it does not change the command behaviour.
COMMAND_TYPE_TO_ICON = {
    1: "mdi:lightbulb",          # Luci
    2: "mdi:gate",               # Cancello
    3: "mdi:radiator",           # Riscaldamento
    4: "mdi:air-conditioner",    # Condizionatore
    5: "mdi:sprinkler",          # Irrigatore
    6: "mdi:window-shutter",     # Tapparella
    7: "mdi:garage",             # Serranda
    8: "mdi:thermostat",         # Termostato
    9: "mdi:door",               # Porta
    10: "mdi:bell",              # Chime
    11: "mdi:thermostat",        # Termostato
}
COMMAND_DEFAULT_ICON = "mdi:toggle-switch"
# hass.data key: command types the switches were created with (reload on change)
DATA_COMMAND_TYPES_AS_CONTROLS = "command_types_as_controls"

# Trouble ID to description mapping (from labelTrouble.xml t0-t15)
TROUBLE_ID_TO_DESCRIPTION = {
    0: {"en": "Panel tamper", "it": "Tamper centrale"},
    1: {"en": "Panel network anomaly", "it": "Anomalia rete centrale"},
    2: {"en": "Panel fuse 1 failure", "it": "Avaria fusib.1 centrale"},
    3: {"en": "Panel fuse 2 failure", "it": "Avaria fusib.2 centrale"},
    4: {"en": "Panel fuse 3 failure", "it": "Avaria fusib.3 centrale"},
    5: {"en": "Phone line absent", "it": "Assenza linea telefonica"},
    6: {"en": "GSM anomaly", "it": "Anomalia GSM"},
    7: {"en": "Panel battery anomaly", "it": "Anomalia batteria centrale"},
    8: {"en": "Video battery anomaly", "it": "Anomalia batteria video"},
    9: {"en": "Panel battery alarm", "it": "Allarme batteria centrale"},
    10: {"en": "Video battery alarm", "it": "Allarme batteria video"},
    11: {"en": "Panel system tamper", "it": "Manomissione sistema centrale"},
    12: {"en": "Video system tamper", "it": "Manomissione sistema video"},
    13: {"en": "SIM RF module anomaly", "it": "Anomalia modulo rf SIM"},
    14: {"en": "SIM card expired", "it": "Scheda SIM scaduta"},
    15: {"en": "Insufficient credit", "it": "Credito residuo insufficiente"}
}

# Alarm hex to HA state mapping (priority states checked first)
ALARM_HEX_TO_HA_STATE = {
    "0E": "arming",              # inserimento_ritardato
    "0D": "arming",              # non_in_allarme_con_ritardo
    "0A": "arming",              # non_in_allarme_con_ritardo_parziale
    "8D": "pending",             # pre_allarme
    "88": "triggered",           # in_allarme_gsm_escluso
    "8C": "triggered"            # in_allarme
}

ALARM_HEX_TO_AP_STATE ={
    "08": "disarmed_gsm_excluded",   # Rest (no GSM)
    "0C": "disarmed",                # Rest
    "0E": "arming",                  # Arming (entry delay)
    "0A": "arming",                  # Arming (entry delay)
    "0D": "armed_with_delay",        # Armed (exit delay)
    "8D": "pending",                 # Pre-alarm
    "8C": "triggered",               # ALARM TRIGGERED
    "88": "triggered_gsm_excluded"   # ALARM TRIGGERED (no GSM)
}

# Domotic module states (commands > 80)
# Each channel uses 1 byte (2 hex chars)
DOMOTIC_MODULE_HEX_TO_STATE = {
    "00": "off",     # Module is OFF
    "07": "on",      # Module is ON
    # Additional states can be added here as needed (extensible)
    # Example:
    # "03": "dimmed",
    # "05": "flashing",
}

# Domotic module configuration
# First command ID for domotic modules (adjust if your panel uses different IDs)
DOMOTIC_MODULE_FIRST_COMMAND_ID = 145  # Module 0 = commands 145-146, module 1 = 147-148, etc.
# Change to 81 if your domotic modules start from command 81

# Data keys
DATA_COORDINATOR = "coordinator"
DATA_UPDATE_LISTENER = "update_listener"
DATA_CONFIG = "config"

# Availability: on a failed poll or a malformed/truncated answer the last good
# values are kept; entities become unavailable only when the panel has not
# given a valid answer for this many seconds.
CONF_UNAVAILABLE_AFTER = "unavailable_after"      # option (s)
DEFAULT_UNAVAILABLE_AFTER = 60
UNAVAILABLE_AFTER_MIN = 10
UNAVAILABLE_AFTER_MAX = 3600
# A <si> whose length differs from the last good one is treated as a corrupted
# answer; a new length is accepted after this many consecutive answers
# (e.g. after a firmware update).
SI_LENGTH_CHANGE_CONFIRMATIONS = 3

# Command switches: when enabled, a switch turns ON/OFF only when the panel
# status reports the change (no optimistic state). Lets time-based covers
# ("wait for relay confirmation") start timing when the panel output is active.
CONF_CONFIRMED_COMMAND_STATE = "confirmed_command_state"  # option (bool)
DEFAULT_CONFIRMED_COMMAND_STATE = False
