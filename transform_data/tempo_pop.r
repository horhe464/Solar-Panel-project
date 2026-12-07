library(TEMPO)
library(writexl)

download_uat_population <- function(year = 2025) {
  meta <- tempo_meta("POP107D", language = "ro")
  counties <- setdiff(trimws(meta$values$Judete$label), "TOTAL")
  localities <- setdiff(trimws(meta$values$Localitati$label), "TOTAL")

  raw_df <- tempo_get(
    code = "POP107D",
    filters = list(
      "Varste si grupe de varsta" = "Total",
      "Sexe" = "Total",
      "Judete" = counties,
      "Localitati" = localities,
      "Ani" = paste("Anul", year)
    ),
    language = "ro",
    tidy = TRUE,
    progress = FALSE
  )

  siruta_uat <- trimws(raw_df$Localitati)
  result_df <- data.frame(
    County = trimws(raw_df$Judete),
    SIRUTA_UAT = siruta_uat,
    SIRUTA = sub("\\s+.*$", "", siruta_uat),
    UAT = trimws(sub("^[0-9]+\\s+", "", siruta_uat)),
    Year = as.integer(raw_df$Ani),
    Population = as.numeric(raw_df$value)
  )

  write_xlsx(result_df, "raw_data/population_per_uat.xlsx")
  return(result_df)
}

args <- commandArgs(trailingOnly = TRUE)
year <- if (length(args) >= 1) args[1] else 2025
download_uat_population(year)
