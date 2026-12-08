#!/system/bin/sh
# Live A/B: AUTO (both antennas, MRC) vs ant3, canvas + status, ~20 s total.
D=/data/local/tmp/odji
O=/tmp/liveab
rm -rf $O
mkdir -p $O
for mode in auto ant3 auto2; do
  m=$mode; [ "$m" = "auto2" ] && m=auto
  echo "set-antenna $m" >> $D/analog.cmd
  sleep 3
  for i in 1 2 3 4; do
    cp $D/sdr-canvas.bin $O/c_${mode}_$i.bin
    grep -E "signal_db|ant_mask|cvbs|snap_" $D/analog.status | tr '\n' ' ' > $O/s_${mode}_$i.txt
    sleep 1
  done
done
echo "set-antenna auto" >> $D/analog.cmd
ls $O | wc -l
echo LIVE_AB_DONE
