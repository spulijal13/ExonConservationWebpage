"""Explicit search field mappings shared by forms and query construction."""

from django.db.models import Case, F, IntegerField, Value, When
from django.db.models.functions import Cast, Concat, Lower, NullIf, StrIndex, Substr


FILTER_FIELDS = {
    'chromosome': 'chrm', 'gene_name': 'name', 'start_position': 'start_position',
    'end_position': 'end_position', 'length': 'length', 'exon_number': 'exon_number',
    'total_exon': 'total_exon', 'exon_type': 'exon_type', 'splice_site_3': 'ss_score3',
    'splice_site_5': 'ss_score5', 'phylo_p': 'phylo_p', 'ultra_in': 'ultra_in',
    'ultrain_score_20pct_pm3': 'ultrain_score_20pct_pm3',
}

COMPARISON_FIELDS = {
    name: FILTER_FIELDS[name]
    for name in ('length', 'total_exon', 'splice_site_3', 'splice_site_5',
                 'phylo_p', 'ultra_in', 'ultrain_score_20pct_pm3')
}
COMPARISON_CHOICES = [('eq', '='), ('gt', '>'), ('lt', '<'), ('gte', '>='), ('lte', '<=')]
COMPARISON_LOOKUPS = {'eq': 'exact', 'gt': 'gt', 'lt': 'lt', 'gte': 'gte', 'lte': 'lte'}


def filter_exons(query, data):
    """Apply validated SearchForm data without evaluating the queryset."""
    # Coordinate bounds select fully contained exons, not all overlaps.
    filters = {}
    for field, lookup in (
        ('chromosome', 'chrm'),
        ('start_position', 'start_position__gte'), ('end_position', 'end_position__lte'),
        ('exon_type', 'exon_type'),
    ):
        value = data.get(field)
        if value is not None and value != '':
            filters[lookup] = value
    if data.get('gene_name'):
        lookup = 'name__iexact' if data.get('gene_exact_match') else 'name__icontains'
        filters[lookup] = data['gene_name']
    # Rank 2 matches '2' and '2_8', but not '20_8'.
    if data.get('exon_number') is not None:
        filters['exon_number__regex'] = rf"^{data['exon_number']}(_|$)"
    for field, column in COMPARISON_FIELDS.items():
        value = data.get(field)
        if value is not None:
            lookup = COMPARISON_LOOKUPS[data.get(field + '_comparison') or 'eq']
            filters[f'{column}__{lookup}'] = value
    return query.filter(**filters)


def order_exons(query):
    """Use the same chromosome/gene/rank order for pages, windows, and exports."""
    chromosomes = [f'chr{number}' for number in range(1, 23)] + ['chrx', 'chry', 'chrm', 'chrmt']
    # Read the first number in both '7_8' (hg19) and '7' (hg38).
    rank_text = Substr('exon_number', 1, StrIndex(Concat('exon_number', Value('_')), Value('_')) - 1)
    return query.alias(
        sort_chromosome=Lower(NullIf('chrm', Value(''))),
        sort_gene=Lower(NullIf('name', Value(''))),
    ).alias(
        sort_chromosome_rank=Case(
            *[When(sort_chromosome=name, then=Value(index)) for index, name in enumerate(chromosomes)],
            default=Value(len(chromosomes)), output_field=IntegerField(),
        ),
        # Guard the cast: missing, malformed, or oversized ranks sort last.
        sort_exon_rank=Case(
            When(exon_number__regex=r'^[0-9]{1,9}(_.*)?$', then=Cast(rank_text, IntegerField())),
            default=Value(None), output_field=IntegerField(),
        ),
    ).order_by(
        'sort_chromosome_rank',
        F('sort_chromosome').asc(nulls_last=True),
        F('sort_gene').asc(nulls_last=True),
        # Strand never changes exon rank order; ID breaks ties consistently.
        F('sort_exon_rank').asc(nulls_last=True),
        'exon_id',
    )
