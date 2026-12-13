from pathlib import Path
from setuptools import Extension, setup
import pybind11

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

ext_modules = [
    Extension(
        "cromos_core",
        sources=[str(HERE / "cromos_core.cpp")],
        include_dirs=[
            pybind11.get_include(),
            str(ROOT / "native" / "memory" / "include"),
        ],
        language="c++",
    ),
]

setup(
    name="cromos_core",
    ext_modules=ext_modules,
)