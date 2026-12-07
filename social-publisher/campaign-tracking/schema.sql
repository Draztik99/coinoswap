-- Reference PostgreSQL schema; run only on the actual site's approved private database.
CREATE TABLE social_campaigns (
  ref text PRIMARY KEY CHECK (ref ~ '^cs-(fb|tg|li|x)-(dr|ws|wg)-20[0-9]{6}$'),
  platform text NOT NULL CHECK (platform IN ('facebook','telegram','linkedin','x')),
  campaign text NOT NULL CHECK (campaign IN ('daily_rates','why_swap','weekly_gainers')),
  publish_day date NOT NULL,
  enabled boolean NOT NULL DEFAULT false,
  UNIQUE(platform,campaign,publish_day)
);
CREATE TABLE social_arrival_counts (
  ref text NOT NULL REFERENCES social_campaigns(ref),
  arrival_day date NOT NULL,
  arrivals bigint NOT NULL DEFAULT 0 CHECK (arrivals >= 0),
  PRIMARY KEY(ref,arrival_day)
);
-- Restrict both tables to backend credentials. No public SELECT or raw event table.
