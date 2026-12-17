from pathlib import Path

import pytest

from fixtures import (LATEX_LETTER, MARKDOWN_LETTER, ORIGINAL_PAGES, REVISED_PAGES, make_pdf, make_tex,
                      write)


@pytest.fixture(scope="session")
def files(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("manuscripts")
    return {
        "pdf": make_pdf(d / "revised.pdf", REVISED_PAGES),
        "pdf_plain": make_pdf(d / "revised-no-numbers.pdf", REVISED_PAGES, line_numbers=False),
        "tex": make_tex(d / "revised.tex", REVISED_PAGES),
        "orig_pdf": make_pdf(d / "original.pdf", ORIGINAL_PAGES, line_numbers=False),
        "orig_tex": make_tex(d / "original.tex", ORIGINAL_PAGES),
        "md": write(d / "response.md", MARKDOWN_LETTER),
        "latex": write(d / "response.tex", LATEX_LETTER),
    }
