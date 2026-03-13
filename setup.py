from setuptools import setup, find_packages
from pathlib import Path

long_description = (Path(__file__).parent / "README.md").read_text(encoding="utf-8")

setup(
    name="claude-token-optimizer",
    version="2.0.0",
    description="Claude Opus 4.6 Token Optimizer — estimate costs, compress prompts, chunk files, and budget tokens",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Vaibhav Sunkaria",
    url="https://github.com/Vaibhav-Sunkaria/claude-token-optimizer",
    python_requires=">=3.10",
    packages=find_packages(),
    entry_points={
        "console_scripts": [
            "claude-optimizer=claude_token_optimizer.optimizer:main",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Environment :: Console",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Utilities",
        "Intended Audience :: Developers",
    ],
    keywords=[
        "claude", "anthropic", "token", "optimizer", "cost", "estimation",
        "prompt", "compression", "llm", "api", "cli",
    ],
    project_urls={
        "Source": "https://github.com/Vaibhav-Sunkaria/claude-token-optimizer",
        "Bug Tracker": "https://github.com/Vaibhav-Sunkaria/claude-token-optimizer/issues",
    },
)
