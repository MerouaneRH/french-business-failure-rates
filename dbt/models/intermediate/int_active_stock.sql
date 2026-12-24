-- Economically active companies by year, sector and department, for the sectors in scope.
select
    stock.stock_year,
    sectors.sector_code,
    stock.department_code,
    cast(sum(stock.active_legal_units) as integer) as active_companies
from {{ ref('stg_insee__active_legal_units') }} as stock
inner join {{ ref('naf_division_sector') }} as sectors
    on stock.naf_division = sectors.naf_division
where sectors.naf_version = 'NAFRev2' and sectors.in_scope
group by stock.stock_year, sectors.sector_code, stock.department_code
