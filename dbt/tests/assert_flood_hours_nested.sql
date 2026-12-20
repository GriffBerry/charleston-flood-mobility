-- Higher thresholds can never have more hours than lower ones.
select year
from {{ ref('mart_exposure_yearly') }}
where hours_major > hours_moderate
   or hours_moderate > hours_minor
   or hours_minor > hours_observed
   or hours_observed > hours_possible
