-- فاز چهار: بهینه‌سازی queryهای جست‌وجو و فیلتر پنل
-- پس از migrations/0001_initial.sql اجرا شود.
CREATE INDEX IF NOT EXISTS businesses_category_idx ON businesses (lower(category));
CREATE INDEX IF NOT EXISTS businesses_city_idx ON businesses (lower(city));
CREATE INDEX IF NOT EXISTS businesses_region_idx ON businesses (lower(region));
CREATE INDEX IF NOT EXISTS businesses_active_idx ON businesses (is_active);
CREATE INDEX IF NOT EXISTS businesses_last_seen_idx ON businesses (last_seen_at DESC);
CREATE INDEX IF NOT EXISTS businesses_coordinates_idx ON businesses (latitude, longitude)
    WHERE latitude IS NOT NULL AND longitude IS NOT NULL;

CREATE INDEX IF NOT EXISTS businesses_country_code_idx ON businesses (lower(country_code));
