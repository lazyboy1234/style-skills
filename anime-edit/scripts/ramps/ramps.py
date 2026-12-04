# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile", "scipy"]
# ///
"""Evaluate independent editor curves, render a stereo audio ramp, or export sampled lanes."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.ndimage import map_coordinates
from scipy.signal import butter, sosfiltfilt
import soundfile as sf


def bounce_out(x):
    return np.select([x < 1/2.75, x < 2/2.75, x < 2.5/2.75],
                     [7.5625*x*x, 7.5625*(x-1.5/2.75)**2+.75,
                      7.5625*(x-2.25/2.75)**2+.9375],
                     7.5625*(x-2.625/2.75)**2+.984375)


def ease(x, name):
    """The segment from key A to B uses the easing given on key A."""
    x = np.asarray(x, dtype=float)
    if name == 'linear':
        return x
    if name == 'hold':
        return np.where(x < 1, 0., 1.)
    if name == 'smooth':
        return x*x*(3-2*x)
    if name == 'smoother':
        return x**3*(10+x*(-15+6*x))
    family, direction = next(((name[:-len(suffix)], suffix[1:])
                              for suffix in ('-in-out', '-in', '-out')
                              if name.endswith(suffix)), (name, 'in-out'))
    powers = {'quad':2,'cubic':3,'quart':4,'quint':5}
    if family in powers:
        base = lambda t: t**powers[family]
    elif family == 'sine':
        base = lambda t: 1-np.cos(np.pi*t/2)
    elif family == 'exponential':
        base = lambda t: np.where(t==0, 0., 2.**(10*(t-1)))
    elif family == 'circular':
        base = lambda t: 1-np.sqrt(np.maximum(0,1-t*t))
    elif family == 'back':
        base = lambda t: 2.70158*t**3-1.70158*t*t
    elif family == 'bounce':
        base = lambda t: 1-bounce_out(1-t)
    elif family == 'elastic':
        base = lambda t: np.where((t==0)|(t==1),t,
                                  -2.**(10*t-10)*np.sin((10*t-10.75)*(2*np.pi/3)))
    else:
        raise ValueError(f'Unknown easing {name!r}')
    if direction == 'in':
        return base(x)
    if direction == 'out':
        return 1-base(1-x)
    return np.where(x<.5, .5*base(2*np.minimum(x,.5)),
                    1-.5*base(2*(1-np.maximum(x,.5))))


def lane(times, keys):
    if not keys:
        raise ValueError('Each lane needs at least one key.')
    if any(len(k) not in (2,3) for k in keys):
        raise ValueError('A key is [seconds, value, easing to following key].')
    tx=np.array([k[0] for k in keys],dtype=float)
    values=np.array([k[1] for k in keys],dtype=float)
    if len(tx)>1 and np.any(np.diff(tx)<=0):
        raise ValueError('Key times must increase strictly.')
    if not np.isfinite(tx).all() or not np.isfinite(values).all():
        raise ValueError('Keys must contain finite numbers.')
    out=np.full(times.shape,values[0],dtype=float)
    out[times>=tx[-1]]=values[-1]
    for i, (start,end) in enumerate(zip(tx,tx[1:])):
        subset=(times>=start)&(times<end)
        curve=keys[i][2] if len(keys[i])==3 else 'linear'
        u=ease((times[subset]-start)/(end-start),curve)
        out[subset]=values[i]+u*(values[i+1]-values[i])
    return out


def playback(times, keys, source_in):
    rate = lane(times,keys)
    if np.min(rate)<=0 or not np.isfinite(rate).all():
        raise ValueError('Playback rate must stay above zero, including easing overshoot.')
    return source_in+cumulative_trapezoid(rate,times,initial=0),rate


def audio(source, out, plan):
    pcm, rate=sf.read(source,always_2d=True,dtype='float32')
    count=round(plan['duration']*rate)
    if count<=0:
        raise ValueError('Duration must be positive.')
    t=np.arange(count)/rate
    indices,speed=playback(t,plan.get('speed',[[0,1]]),plan.get('source_in',0))
    indices *= rate
    if indices[0]<0 or indices[-1]>len(pcm)-1+1e-6:
        raise ValueError(f'Playback reaches {indices[-1]/rate:.4f} seconds, outside the source.')
    if np.all(speed==1) and abs(indices[0]-round(indices[0]))<1e-6:
        first=round(indices[0])
        result=pcm[first:first+count].copy()
    else:
        # Reserve some Nyquist headroom when a clip can play faster than source.
        # For intentional extreme pitch drops, choose a suitable source sample rate.
        top=float(np.max(speed))
        result=np.stack([map_coordinates(channel,[indices],order=3,mode='nearest')
                         for channel in pcm.T],axis=1)
        if top>1.05:
            filtered=sosfiltfilt(butter(8,.90/top,output='sos'),pcm,axis=0).astype(np.float32)
            faster=speed>1
            wet=ease(np.clip((speed[faster]-1)/.05,0,1),'smooth').astype(np.float32)
            limited=np.stack([map_coordinates(channel,[indices[faster]],order=3,mode='nearest')
                              for channel in filtered.T],axis=1)
            result[faster]+=(limited-result[faster])*wet[:,None]
    gains=lane(t,plan.get('gain_db',[[0,0]]))
    result*=np.power(10,gains/20)[:,None]
    peak=float(np.max(np.abs(result)))
    if peak>=1:
        raise ValueError(f'Ramp exceeded 0 dBFS ({peak:.3f}). Lower gain or use a separate master limiter.')
    candidate=out.with_name(out.stem+'.pending.wav')
    sf.write(candidate,result,rate,subtype='FLOAT')
    candidate.replace(out)
    print(json.dumps({'samples':len(result),'sample_rate':rate,'sample_peak_dbfs':20*np.log10(max(peak,1e-12)),
                      'source_end_seconds':float(indices[-1]/rate),
                      'speed_range':[float(np.min(speed)),float(np.max(speed))]}))


def table(out, plan, fps):
    if fps<=0 or plan['duration']<=0:
        raise ValueError('FPS and duration must be positive.')
    t=np.arange(round(plan['duration']*fps)+1,dtype=float)/fps
    source,rates=playback(t,plan.get('speed',[[0,1]]),plan.get('source_in',0))
    data={'seconds':t.tolist(),'source_seconds':source.tolist(),'speed':rates.tolist()}
    for name, keys in plan.get('lanes',{}).items():
        if name in data:
            raise ValueError(f'Reserved lane name {name}')
        data[name]=lane(t,keys).tolist()
    out.write_text(json.dumps(data,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    for name in ('audio','table'):
        p=sub.add_parser(name)
        p.add_argument('plan',type=Path)
        p.add_argument('out',type=Path)
        if name=='audio':
            p.add_argument('--source',type=Path,required=True)
        else:
            p.add_argument('--fps',type=float,default=30)
    a=parser.parse_args()
    plan=json.loads(a.plan.read_text())
    if a.cmd=='audio':
        audio(a.source,a.out,plan)
    else:
        table(a.out,plan,a.fps)


if __name__=='__main__':
    main()
