# Independent base R implementation of M4 Quarterly point scores.
# Rscript --vanilla verify.R INPUT_DIR forecasts.csv
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2L) stop("Expected INPUT_DIR and forecasts.csv")
input <- function(name) file.path(args[1], name)
ids <- paste0("Q", seq_len(24000L))

align <- function(keys, path) {
  if (length(keys) != length(ids) || anyDuplicated(keys) || !setequal(keys, ids))
    stop("Missing, unexpected or duplicate quarterly IDs in ", path)
  match(ids, keys)
}

info <- read.csv(input("M4-info.csv"), colClasses = "character")
info <- info[info$SP == "Quarterly", ]
info <- info[align(info$M4id, "metadata"), ]
finance <- info$category == "Finance"
stopifnot(all(info$Frequency == "4"), all(info$Horizon == "8"), sum(finance) == 5305L)

# Drop trailing empty fields before splitting each variable-length training row.
# This avoids expanding 24,000 histories into a wide padded numeric matrix.
read_scales <- function(path) {
  rows <- readLines(path, warn = FALSE)[-1L]
  rows <- gsub('"', '', sub(",+$", "", rows))
  order <- align(sub(",.*", "", rows), path)
  vapply(strsplit(rows[order], ",", fixed = TRUE), function(fields) {
    x <- as.numeric(fields[-1L])
    if (length(x) <= 4L || any(!is.finite(x))) stop("Invalid history for ", fields[1])
    mean(abs(diff(x, lag = 4L)))
  }, numeric(1))
}
scales <- read_scales(input("Quarterly-train.csv"))
if (any(!is.finite(scales) | scales <= 0)) stop("Undefined MASE denominator")

panel <- function(path, header, archive = FALSE) {
  lines <- readLines(path, warn = FALSE)
  if (archive) lines <- c(lines[1], grep('^"?Q', lines, value = TRUE))
  frame <- read.csv(text = lines, colClasses = "character", check.names = FALSE,
                    fill = FALSE, row.names = NULL)
  if (!identical(names(frame), header)) stop("Unexpected header in ", path)
  index <- align(frame[[1]], path)
  # Organizer submission templates use F1..F48 or X1..X48.
  # Only F1 through F8 are scored for quarterly series.
  values <- as.matrix(frame[index, 2:9])
  storage.mode(values) <- "double"
  if (any(!is.finite(values))) stop("Missing or invalid target or forecast in ", path)
  values
}

truth <- panel(input("Quarterly-test.csv"), paste0("V", 1:9))
metrics <- function(pred) {
  error <- abs(truth - pred)
  smape <- rowMeans(200 * error / (abs(truth) + abs(pred)))
  mase <- rowMeans(error) / scales
  rbind(Finance = c(smape = mean(smape[finance]), mase = mean(mase[finance])),
        Quarterly = c(smape = mean(smape), mase = mean(mase)))
}

scores <- list(candidate = metrics(panel(args[2], c("id", paste0("h", 1:8)))))
for (method in c("Naive2", "Theta", "Com", "ETS", "MLP", "RNN", "118")) {
  path <- input(paste0("submission-", method, ".csv"))
  prefix <- if (method %in% c("ETS", "MLP", "RNN")) "X" else "F"
  scores[[method]] <- metrics(panel(path, c("id", paste0(prefix, 1:48)), TRUE))
}
result <- do.call(rbind, lapply(names(scores), function(method) {
  x <- scores[[method]]
  data.frame(scope = rownames(x), method = method, x, owa = rowMeans(x / scores$Naive2))
}))
if (any(!is.finite(as.matrix(result[3:5])))) stop("Undefined aggregate score")
write.csv(result, row.names = FALSE, quote = FALSE)
