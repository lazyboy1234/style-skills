#!/bin/sh
# Bespoke percussive SFX synthesised with ffmpeg (no samples, no licences). 48 kHz stereo WAV.
#   sh sfx.sh thump|ring|slash|crack OUT.wav [gain_dB]
#   thump: sub chirp 135 to 45 Hz (hits, landings)   ring: inharmonic metal partials (wheel turn, blade)
#   slash: band-passed noise swipe (cuts, wipes)      crack: click plus thump (impact frame, glass)
k=$1; o=$2; g=${3:-0}; F="ffmpeg -nostdin -y -v error"
case $k in
  thump) $F -f lavfi -i "aevalsrc='0.9*sin(2*PI*(45*t+3.6*(1-exp(-25*t))))*exp(-6*t)':s=48000:d=0.7" -af "volume=${g}dB" -ac 2 "$o";;
  ring)  $F -f lavfi -i "aevalsrc='0.28*(sin(2*PI*523*t)+0.6*sin(2*PI*1307*t)*exp(-2*t)+0.4*sin(2*PI*2011*t)*exp(-4*t)+0.25*sin(2*PI*3150*t)*exp(-7*t))*exp(-2.6*t)+0.5*exp(-400*t)*sin(2*PI*4000*t)':s=48000:d=1.6" -af "volume=${g}dB" -ac 2 "$o";;
  slash) $F -f lavfi -i "anoisesrc=d=0.3:c=white:r=48000:a=0.8" -af "bandpass=f=3200:width_type=o:w=1.6,afade=t=in:d=0.04:curve=exp,afade=t=out:st=0.06:d=0.24:curve=exp,volume=${g}dB" -ac 2 "$o";;
  crack) $F -f lavfi -i "anoisesrc=d=0.6:c=pink:r=48000:a=1" -f lavfi -i "aevalsrc='0.8*sin(2*PI*(50*t+2.4*(1-exp(-30*t))))*exp(-8*t)':s=48000:d=0.6" -filter_complex "[0]highpass=f=1500,afade=t=out:st=0:d=0.06:curve=exp[n];[n][1]amix=inputs=2:normalize=0,volume=${g}dB" -ac 2 "$o";;
  *) echo "usage: sh sfx.sh thump|ring|slash|crack OUT.wav [gain_dB]"; exit 2;;
esac && echo "$o"
