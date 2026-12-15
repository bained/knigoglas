"""Тестове за премахването на повторения на вече прочетен текст."""
from __future__ import annotations

from src.extract import _classify_blocks, _body_of
from src.models import Block, BlockKind
from src.normalize_bg import clean_inline
from src.pipeline import drop_repeats

K = BlockKind.PARAGRAPH


def _b(text: str) -> Block:
    return Block(kind=K, text=text)


def test_replay_of_split_quote_is_removed() -> None:
    """Реалният случай: ред се чете, а после същият ред по ред (епиграф)."""
    blocks = [
        _b("„Нормата“ е равносилна на желязна логика. Да не си строшите зъбите!"),
        _b("„Нормата“ е равносилна на желязна логика."),
        _b("Да не си строшите зъбите!"),
        _b("Ако бяхте на моето място…"),
    ]
    assert [b.text for b in drop_repeats(blocks, "Шегата")] == ["Ако бяхте на моето място…"]


def test_adjacent_duplicate_is_removed() -> None:
    blocks = [_b("Костилка."), _b("Костилка."), _b("Друго.")]
    assert [b.text for b in drop_repeats(blocks)] == ["Костилка.", "Друго."]


def test_first_block_equal_title_is_removed() -> None:
    blocks = [_b("Заглавие"), _b("Първи абзац.")]
    assert [b.text for b in drop_repeats(blocks, "Заглавие")] == ["Първи абзац."]


def test_real_dialogue_repetition_is_kept() -> None:
    """„— Да. / — Да.“ е истински диалог — НЕ бива да се маха."""
    blocks = [_b("— Да."), _b("— Да."), _b("— Не!")]
    assert [b.text for b in drop_repeats(blocks)] == ["— Да.", "— Не!"]


def test_epigraph_in_blockquote_is_not_read_twice() -> None:
    """Регресия: find_all(set) връщаше <p> под <blockquote> два пъти."""
    html = ('<html><body><div class="section">'
            '<h2>Заглавие</h2>'
            '<blockquote class="epigraph"><p> „Сърцето — с Бога.“ </p>'
            '<p> Да не си строшите зъбите! </p></blockquote>'
            '<p> Първи абзац. </p>'
            '<p> Втори абзац. </p>'
            '</div></body></html>')
    blocks = _classify_blocks(_body_of(html))
    texts = [b.text for b in blocks]
    # <h2> и <p> в blockquote + 2 параграфа — по един път всеки
    assert len(texts) == len(set(texts)), texts
    assert "„Сърцето — с Бога.“" in texts
    assert "Да не си строшите зъбите!" in texts


def test_nested_list_items_do_not_duplicate_text() -> None:
    """<li><p>текст</p></li> — текстът да не се чете два пъти."""
    html = ('<html><body><ul><li><p>Първи елемент.</p></li>'
            '<li><p>Втори елемент.</p></li></ul></body></html>')
    texts = [b.text for b in _classify_blocks(_body_of(html))]
    assert texts == ["Първи елемент.", "Втори елемент."], texts
