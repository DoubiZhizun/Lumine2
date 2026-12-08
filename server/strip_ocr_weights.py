"""Build-only: remove default weights bundled inside the pinned RapidOCR wheel.

Invoke in the SAME Docker RUN that installs the wheel, before committing its
layer. All OCR weights must instead come from an external /models mount.
"""
import importlib.util
from pathlib import Path


def main():
    spec=importlib.util.find_spec('rapidocr')
    root=Path(spec.origin).parent
    models=root/'models'
    if models.is_symlink():
        raise RuntimeError('Refusing to follow a model-directory symlink')
    removed=0
    for path in models.glob('*.onnx'):
        if path.is_symlink() or not path.is_file():
            raise RuntimeError('Unexpected packaged model entry')
        path.unlink();removed+=1
    if list(root.rglob('*.onnx')):
        raise RuntimeError('Unexpected OCR weights remain in the installed wheel')
    print(f'Removed {removed} bundled OCR weights; external model mount required')


if __name__=='__main__':main()
