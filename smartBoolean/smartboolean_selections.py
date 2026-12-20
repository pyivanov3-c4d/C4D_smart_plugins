"""Preserve selection membership through planar reconstruction."""
from collections import defaultdict
import smartboolean_cleanup as g
import smartboolean_retopology as r
from smartboolean_spatial import BoxIndex, bounds

def point_in_polygon(x, y, ring, tolerance):
    inside = False
    count = len(ring)
    for i in range(count):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % count]
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        if length2 > 0:
            t = max(0., min(1., ((x - x1) * dx + (y - y1) * dy) / length2))
            px, py = x1 + t * dx, y1 + t * dy
            if (x - px) ** 2 + (y - py) ** 2 <= tolerance * tolerance:
                return True
        if (y1 > y) != (y2 > y):
            xint = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xint:
                inside = not inside
    return inside


def polygons(points, faces, new_points, new_faces, selected, tolerance,
             resolve_mixed=False):
    def key(p): return tuple(round(v/tolerance) for v in p)
    def plane(p,f):
        n=r.normal(p,f)
        return tuple(round(v,6) for v in n)+(round(g.dot(n,p[f[0]]),6),)
    exact={tuple(sorted(key(points[v]) for v in f)):i for i,f in enumerate(faces)}
    groups=defaultdict(list)
    for i,f in enumerate(faces):groups[plane(points,f)].append(i)
    def axes(pts,f):
        n=r.normal(pts,f)
        axis=max(range(3),key=lambda k:abs(n[k]))
        return [k for k in range(3) if k!=axis]
    def contains(old_index, centroid):
        old_face=faces[old_index]
        ring_axes=axes(points,old_face)
        ring=[(points[v][ring_axes[0]],points[v][ring_axes[1]]) for v in old_face]
        return point_in_polygon(centroid[ring_axes[0]],centroid[ring_axes[1]],
                                ring,tolerance)
    result=[]
    for i,f in enumerate(new_faces):
        old=exact.get(tuple(sorted(key(new_points[v]) for v in f)))
        if old is not None: member=old in selected
        else:
            members=groups.get(plane(new_points,f),[])
            states={index in selected for index in members}
            if not states:
                member=False
            elif len(states)==1:
                member=next(iter(states))
            elif resolve_mixed:
                centroid=tuple(sum(new_points[v][k] for v in f)/len(f)
                               for k in range(3))
                containing={index in selected for index in members
                            if contains(index,centroid)}
                if len(containing)==1:
                    member=next(iter(containing))
                elif containing:
                    # Ambiguous coplanar patch: keep the transfer non-fatal;
                    # only the internal bevel selection uses this relaxed mode.
                    member=sum(containing)*2>len(containing)
                else:
                    chosen=sum(1 for index in members if index in selected)
                    member=chosen*2>len(members)
            else:
                raise ValueError('Rebuild crosses a polygon selection boundary')
        if member:result.append(i)
    return result

def edges(points, faces, new_points, new_faces, selected, tolerance):
    def slots(f):
        return [(0,f[0],f[1]),(1,f[1],f[2]),(3,f[2],f[0])] if len(f)==3 else [(j,f[j],f[(j+1)%4]) for j in range(4)]
    segments={tuple(sorted((points[a],points[b]))) for i,f in enumerate(faces)
              for j,a,b in slots(f) if 4*i+j in selected}
    segment_list=list(segments)
    index=BoxIndex([bounds(a,b,tolerance) for a,b in segment_list])
    result=[];cache={}
    for i,f in enumerate(new_faces):
        for j,a,b in slots(f):
            A,B=new_points[a],new_points[b];key=tuple(sorted((A,B)))
            if key in segments and g.length(g.sub(B,A))>tolerance:
                result.append(4*i+j);continue
            if key not in cache:
                d=g.sub(B,A);length=g.length(d);intervals=[]
                if length>tolerance:
                    unit=tuple(v/length for v in d)
                    for candidate in index.query(bounds(A,B,tolerance)):
                        C,D=segment_list[candidate]
                        c,e=g.sub(C,A),g.sub(D,A)
                        if g.length(g.cross(c,unit))>tolerance or g.length(g.cross(e,unit))>tolerance:continue
                        lo,hi=sorted((g.dot(c,unit),g.dot(e,unit)))
                        if hi>=0 and lo<=length:intervals.append((max(0,lo),min(length,hi)))
                    end=0.0
                    for lo,hi in sorted(intervals):
                        if lo>end+tolerance:break
                        end=max(end,hi)
                    cache[key]=end>=length-tolerance
                else:cache[key]=False
            if cache[key]:result.append(4*i+j)
    return result
