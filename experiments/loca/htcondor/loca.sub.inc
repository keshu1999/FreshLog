# LOCA settings for submit files, included after site.sub.inc. Keep LOCA_SIF_NAME equal to ../common/loca.env.
# The .sif is 0.71 GB (build of Nov 17). CHTC's file table puts files of 0-1 GB in /home with no special syntax
# (/staging is for files over 1 GB), so it lives in ~/freshlog/sif/ and travels as a plain path.
# build_loca_sif.sh leaves it in /staging, and it is then moved here by hand (README.md in this folder).
LOCA_SIF_NAME = loca-bench-8b6fac49-r20260430-v1.sif
LOCA_SIF_URL  = $ENV(HOME)/freshlog/sif/$(LOCA_SIF_NAME)
