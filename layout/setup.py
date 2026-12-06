import pybind11
from setuptools import Extension, setup

ext_modules = [
    Extension(
        "cromos_core",
        ["cromos_core.cpp"],
        include_dirs=[pybind11.get_include()],
        language="c++",
    ),
]

setup(
    name="cromos_core",
    ext_modules=ext_modules,
)