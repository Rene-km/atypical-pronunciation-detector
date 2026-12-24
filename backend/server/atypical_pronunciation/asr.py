"""Speech-to-text with Wav2Vec 2.0.

``torch`` is imported lazily and the model is loaded once per process on first
use, so the web process (and the test suite) start fast and don't need the ML
dependencies installed unless a transcription is actually requested.
"""
from functools import lru_cache


@lru_cache(maxsize=1)
def _load():
    import torch
    import torchaudio

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    bundle = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H
    model = bundle.get_model().to(device).eval()
    return torch, torchaudio, device, bundle, model, bundle.get_labels()


def _greedy_ctc_decode(torch, emission, labels, blank=0) -> str:
    """Collapse repeats and drop blanks from the arg-max path."""
    indices = torch.argmax(emission, dim=-1)
    indices = torch.unique_consecutive(indices, dim=-1)
    return "".join(labels[i] for i in indices if i != blank)


def transcribe(audio_path: str) -> str:
    """Return the lower-cased transcript of the audio file at ``audio_path``."""
    torch, torchaudio, device, bundle, model, labels = _load()

    waveform, sample_rate = torchaudio.load(audio_path)
    if waveform.shape[0] > 1:  # downmix to mono
        waveform = waveform.mean(dim=0, keepdim=True)
    if sample_rate != bundle.sample_rate:
        waveform = torchaudio.functional.resample(waveform, sample_rate, bundle.sample_rate)

    with torch.inference_mode():
        emission, _ = model(waveform.to(device))

    transcript = _greedy_ctc_decode(torch, emission[0], labels)
    return transcript.lower().replace("|", " ").strip()
