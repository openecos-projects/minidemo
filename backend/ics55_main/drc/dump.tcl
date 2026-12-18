# The design database carries custom V1 access vias missing from the source LEF.
read_db $::env(DRC_DB)
write_lef $::env(DRC_OUT)/from_db.lef
exit
