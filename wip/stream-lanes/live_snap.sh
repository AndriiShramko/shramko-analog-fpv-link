#!/system/bin/sh
# Live check of s2_sdr_daemon_snap: canvas + status per antenna mode, ~30 s total.
D=/data/local/tmp/odji
O=/tmp/live
rm -rf $O
mkdir -p $O
for mode in auto ant3 ant2 combine; do
  echo "set-antenna $mode" >> $D/analog.cmd
  sleep 3
  for i in 1 2 3 4 5; do
    cp $D/sdr-canvas.bin $O/c_${mode}_$i.bin
    grep -E "signal_db|ant_mask|ant_scan|hsync|cvbs|snap_" $D/analog.status > $O/s_${mode}_$i.txt
    sleep 1
  done
done
echo "set-antenna auto" >> $D/analog.cmd
# two raw snapshots for the record (daemon keeps running; capture via its raw path is not needed)
ls $O | wc -l
echo LIVE_DONE
