"""
Crime BI Platform - Setup Script
"""

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="crime-bi-platform",
    version="1.0.0",
    author="Sanyi",
    description="USA Crime Intelligence Platform - FBI NIBRS + Census data integration",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/crimeBI",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Science/Research",
        "Topic :: Scientific/Engineering :: Information Analysis",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.11",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.11",
    install_requires=[
        "pandas>=2.1.0",
        "polars>=0.19.0",
        "duckdb>=0.9.0",
        "streamlit>=1.28.0",
        "plotly>=5.17.0",
        "scikit-learn>=1.3.0",
        "great-expectations>=0.18.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.4.0",
            "pytest-cov>=4.1.0",
            "black>=23.10.0",
            "pylint>=3.0.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "crime-etl=etl.main:main",
            "crime-dashboard=dashboard.app:main",
        ],
    },
)
