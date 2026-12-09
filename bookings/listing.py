"""Общие помощники для списков: поиск и постраничный вывод."""
from django.core.paginator import Paginator
from django.db.models import Q


def search_q(text, *fields):
    """Поиск по нескольким полям.

    Каждое слово запроса должно встретиться хотя бы в одном из полей (слова связаны «И»,
    поля — «ИЛИ»). SQLite не умеет сравнивать русские буквы без учёта регистра в `icontains`,
    поэтому для каждого слова пробуем несколько вариантов написания: «йога», «ЙОГА», «Йога».
    На PostgreSQL/MySQL это не требуется, но и не мешает.
    """
    result = Q()
    for word in text.split()[:5]:  # не больше 5 слов, чтобы запрос не разрастался
        variants = {word, word.lower(), word.upper(), word.capitalize(), word.title()}
        word_q = Q()
        for field in fields:
            for variant in variants:
                word_q |= Q(**{f"{field}__icontains": variant})
        result &= word_q
    return result


def paginate(request, queryset, per_page=10):
    """Возвращает страницу результатов.

    Номер страницы берётся из ?page=. Мусор (abc, 0, 999) не вызывает ошибку:
    get_page() подставит первую или последнюю страницу.
    К странице добавляем:
      page.elided — номера для ссылок вида 1 … 4 5 6 … 20;
      page.query  — текущие параметры поиска/фильтра без page, чтобы они не терялись
                    при переходе на другую страницу.
    """
    paginator = Paginator(queryset, per_page)
    page = paginator.get_page(request.GET.get("page"))
    page.elided = list(paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1))
    params = request.GET.copy()
    params.pop("page", None)
    page.query = params.urlencode()
    return page
