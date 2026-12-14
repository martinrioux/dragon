
import subprocess
import pkg_resources


def os_call(cmd) -> subprocess.Popen:
    try:
        proc = subprocess.Popen(cmd)
    except:
        print(f"Error in command {cmd}")
        raise
    return proc

class dragonSound:
    @staticmethod
    def growl() -> subprocess.Popen:
        file = pkg_resources.resource_filename("pydragon", "media/growl.wav")
        cmd = ["aplay", file]
        proc = os_call(cmd)
        return proc

    @staticmethod
    def say(text, tts_amplitude=100, tts_speed=110, tts_word_gap=0.9, tts_pitch=60,
            sox_gain=1, sox_reverberance=70, sox_hf_damping=50, sox_pitch=-500, wait=False, save_to="/tmp/dragon_speech_out.wav") -> subprocess.Popen:
        cmd = ["espeak", "-a", str(tts_amplitude), "-v", "mb-fr1", "-s", str(tts_speed), "-g",
                str(tts_word_gap), "-p", str(tts_pitch), "-w", "/tmp/dragon_speech.wav", text]
        proc = os_call(cmd)
        proc.communicate()

        cmd = ["sox", "/tmp/dragon_speech.wav", save_to, "gain", str(sox_gain), "reverb", str(sox_reverberance), str(sox_hf_damping), "pitch", str(sox_pitch)]
        proc = os_call(cmd)
        proc.communicate()

        cmd = ["aplay", "-q", save_to]
        proc = os_call(cmd)

        if wait is True:
            proc.communicate(30)
        return proc

def record_audio():
    import sys
    ds = dragonSound()
    try:
        ds.say(sys.argv[1], save_to=sys.argv[2])
    except:
        print("Error, expected arguments are <text to speak> <destination_file>")