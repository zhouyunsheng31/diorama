"""Vertical colour spans, in logical UI pixels. No third-party dependencies."""


def distance(a,b):
    return abs(a[0]-b[0])+2*abs(a[1]-b[1])+abs(a[2]-b[2])


def minimize(column,cuts,limit):
    try:
        from heapq import heappush, heappop
    except ImportError:
        def heappush(q,v):
            q.append(v)
        def heappop(q):
            v = min(q)
            q.remove(v)
            return v
    n = len(cuts)-1
    start = cuts[:-1]
    sizes = [b-a for a,b in zip(cuts,cuts[1:])]
    colors = [column[i] for i in start]
    left = [i-1 for i in range(n)]
    right = [i+1 for i in range(n)]
    queue = []
    def offer(i):
        if i<0 or right[i]>=len(sizes):
            return
        j = right[i]
        a,b = sizes[i],sizes[j]
        d = distance(colors[i],colors[j])
        heappush(queue,(d*d*a*b//(a+b),i,j,a,b))
    for i in range(n-1):
        offer(i)
    while n>limit:
        _,i,j,a,b = heappop(queue)
        if sizes[i]!=a or sizes[j]!=b or right[i]!=j:
            continue
        colors[i] = tuple((x*a+y*b)//(a+b) for x,y in zip(colors[i],colors[j]))
        sizes[i] += b
        sizes[j] = 0
        right[i] = right[j]
        if right[i]<len(left):
            left[right[i]]=i
        offer(left[i])
        offer(i)
        n -= 1
    return [(0,start[i]) for i in range(1,len(start)) if sizes[i]]


def pack(column,limit):
    # Neighbouring close colours may share a rectangle. If a column is
    # exceptionally dense, preserve its highest-contrast boundaries.
    edges = []
    h = len(column)
    for i in range(1,h):
        if column[i]!=column[i-1]:
            delta = distance(column[i],column[i-1])
            if delta>=10:
                edges.append((delta,i))
    if len(edges)>=limit:
        # Greedy piecewise-constant approximation. Use weighted error so
        # that merging two narrow runs does not erase a broad colour change.
        edges = minimize(column,[0]+[y for d,y in edges]+[h],limit)
    result = []
    start = 0
    for stop in sorted(i for d,i in edges)+[h]:
        rgb = column[start]
        if stop-start>1 and not all(c==rgb for c in column[start:stop]):
            rgb = tuple(sum(c)//len(c) for c in zip(*column[start:stop]))
        result.append((start,stop-start,rgb))
        start = stop
    return result


class Painter(object):
    def __init__(self,get_control,w,h,unit,limit,parent=None):
        self.w,self.h,self.unit,self.limit = w,h,unit,limit
        self.get = get_control
        self.parent = parent
        self.slots = list(range(w))
        self.cache,self.controls,self.pending = {},{},{}
        self.sized = set()
        self.calls = 0

    def shift(self,dx):
        # Move whole vertical columns when following the player east/west.
        if self.parent is None or not dx or abs(dx)>=self.w:
            return
        self.slots = self.slots[dx:]+self.slots[:dx]
        for x,slot in enumerate(self.slots):
            self.parent(slot).SetPosition((x*self.unit,0))
            self.calls += 1

    def draw(self,i,j,colors):
        i = self.slots[i]
        # Frames are emitted column by column. Only commit a complete column.
        if not j:
            self.pending[i] = []
        self.pending[i].extend(colors)
        if j!=self.h-1:
            return
        rows = self.pending.pop(i)
        spans = pack(rows,self.limit)
        old = self.cache.get(i,[])
        if spans==old:
            return
        for index in range(max(len(spans),len(old))):
            k = i*self.limit+index
            if k not in self.controls:
                self.controls[k] = self.get(k)
            node = self.controls[k]
            if index>=len(spans):
                node.SetPosition((-8192,-8192))
                self.calls += 1
                continue
            y,size,color = spans[index]
            prev = old[index] if index<len(old) else None
            if not prev or prev[0]!=y:
                node.SetPosition((0 if self.parent else i*self.unit,y))
                self.calls += 1
            if (prev[1] if prev else self.unit)!=size or (not prev and k in self.sized):
                self.sized.add(k)
                node.SetSize((self.unit,size))
                self.calls += 1
            if not prev or prev[2]!=color:
                node.asImage().SetSpriteColor(tuple(c/255.0 for c in color))
                self.calls += 1

        self.cache[i] = spans
