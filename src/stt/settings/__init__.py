from stt.integration.local import store

RANGES = dict(
    learn_limit=(2, 20),
    silence=(250, 2000),
    sensitivity=(15, 85),
    preroll=(100, 1000),
    maximum=(5, 30),
    threads=(1, 8),
    minimum=(64, 400),
    padding=(50, 500),
    overlap=(200, 1000),
    size=(8, 72),
    margin=(4, 100),
)
SPEECH = dict(
    mode="Dictation",
    keep=True,
    silence=550,
    sensitivity=50,
    preroll=350,
    maximum=15,
    threads=1,
    minimum=150,
    padding=200,
    overlap=500,
)
DEFAULTS = dict(
    learn_limit=3,
    learning=False,
    approximate=False,
    learn_key="Ctrl+Shift+L",
    vocab_profiles="Clean Dictation|Fiction|Custom",
    **SPEECH,
    profile="Clean Dictation",
    custom="",
    disabled_rules="",
    remember=True,
    startup="Remember last state",
    restore=False,
    confirm=True,
    font="",
    size=14,
    wrap=True,
    margin=24,
    shortcuts=True,
    bits=16,
    confirm_recording=True,
)
LOCAL = dict(
    model="parakeet-v2",
    listen=False,
    mic="",
    output="",
    directory="",
    recent="[]",
    last="",
    maximized=False,
    wav_directory="",
)


class Preferences:
    def __init__(self):
        self.user = store("preferences")
        self.local = store("computer")

    def get(self, name):
        local = name in LOCAL
        default = (LOCAL if local else DEFAULTS)[name]
        store = self.local if local else self.user
        try:
            if name == "listen":
                return str(store.value(name, False)).lower() == "true"
            value = store.value(name, default, type=type(default))
            if name in RANGES and not RANGES[name][0] <= value <= RANGES[name][1]:
                return default
            if name == "mode" and value not in ("Dictation", "Record Audio"):
                return default
            if name == "bits" and value not in (16, 32):
                return default
            return value
        except (ValueError, TypeError, OverflowError):
            return default

    def speech(self):
        return dict({key: self.get(key) for key in SPEECH}, model=self.get("model"))

    def set(self, name, value):
        (self.local if name in LOCAL else self.user).setValue(name, value)

    def sync(self):
        self.local.sync()
        self.user.sync()
