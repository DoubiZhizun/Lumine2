"""Manual offline smoke: exactly two read-only external ONNX files, no cache.

CPU execution makes the artifact-completeness check runnable without a spare
GPU. It is a test only; the production container starts CUDA OCR exclusively.
"""
import argparse
import importlib.util
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from sash.ocr_service import OCR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', default='/models/ocr/PP-OCRv6-medium')
    parser.add_argument('--download', action='store_true', help='Exercise the upstream downloader with an empty writable mount')
    args = parser.parse_args()
    models = {task: str(Path(args.model_dir) / f'PP-OCRv6_{task}_medium.onnx') for task in ('det', 'rec')}
    package = Path(importlib.util.find_spec('rapidocr').origin).parent
    assert not list(package.rglob('*.onnx')), 'Packaged weights must be stripped before this check'
    root=Path(args.model_dir)
    if args.download:
        root.mkdir(parents=True,exist_ok=True)
        assert list(root.iterdir()) == [], 'Download smoke requires an empty test directory'
    else:
        assert sorted(p.name for p in root.iterdir()) == sorted(Path(p).name for p in models.values())
    engine = OCR(model_dir=args.model_dir, device='cpu', model_size='medium', threads=1)
    image = Image.new('RGB', (640, 160), 'white')
    ImageDraw.Draw(image).text((20, 40), 'OCR READY 12345', fill='black', font=ImageFont.load_default(size=40))
    buffer = io.BytesIO(); image.save(buffer, format='PNG')
    result = engine.read(buffer.getvalue(), 'offline-artifact-check')
    text = ' '.join(line['text'] for line in result['lines'])
    assert '12345' in text, 'Recognition did not return the synthetic digits'
    recognizer = engine.engine.text_rec.session
    assert recognizer.have_key(), 'Recognition dictionary is not embedded'
    characters = recognizer.get_character_list()
    assert len(characters) > 1000 and '我' in characters
    assert sorted(p.name for p in root.iterdir()) == sorted(Path(p).name for p in models.values())
    assert not list(package.rglob('*.onnx')), 'Smoke must not provision packaged models'
    print(json.dumps({'external_model_files': 2, 'embedded_dictionary': True,
                      'dictionary_characters': len(characters), 'recognized_synthetic_text': text,
                      'initial_empty_mount': args.download,
                      'packaged_weights': 0, 'provider_for_this_test': 'cpu'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
