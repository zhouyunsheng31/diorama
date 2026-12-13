package dev.diorama.bake;

import java.io.*;
import java.util.*;
import dev.diorama.data.ChunkSnapshot;

// Only input and output adapters. TileBaker.java, Projection.java and
// MapStyle.java are compiled directly from the Java tree without edits.
public class Reference {
    public static void main(String[] args) throws Exception {
        var in = new Scanner(new BufferedInputStream(System.in));
        int u=in.nextInt(), v=in.nextInt(), w=in.nextInt(), h=in.nextInt(), layer=in.nextInt();
        var source=new ChunkSource();
        source.ceiling=in.nextInt();
        int n=in.nextInt();
        BlockLooks looks=new BlockLooks();
        for(int i=0;i<n;i++){
            looks.kind[i]=in.nextByte();
            looks.top[i]=in.nextInt();
            looks.side[i]=in.nextInt();
            looks.emission[i]=in.nextInt();
        }
        while(in.hasNextInt()){
            int x=in.nextInt(),y=in.nextInt(),z=in.nextInt(),id=in.nextInt();
            source.voxels.put(source.key(x,y,z),id);
            source.snapshot.maxY=Math.max(source.snapshot.maxY,y);
        }
        var constructor=TileBaker.class.getDeclaredConstructor(TileKey.class,ChunkSource.class,
            BlockLooks.class,boolean.class,Overlays.class);
        constructor.setAccessible(true);
        var baker=constructor.newInstance(new TileKey(layer,0,0),source,looks,false,null);
        var draw=TileBaker.class.getDeclaredMethod("bakePixels",int.class,int.class,int.class,
            int.class,int[].class,byte[].class);
        draw.setAccessible(true);
        int[] output=new int[w*h];
        draw.invoke(baker,u,v,w,h,output,null);
        var out=new BufferedOutputStream(System.out);
        for(int pixel:output) for(int i=0;i<4;i++)out.write(pixel>>>(8*i));
        out.flush();
    }
}
class ChunkSource {
    static final int NO_ROOF=-1;
    int ceiling;
    final Map<Long,Integer> voxels=new HashMap<>();
    final ChunkSnapshot snapshot=new ChunkSnapshot();
    long key(int x,int y,int z){return ((long)x<<40)^(((long)z&0xffffff)<<16)^(y&65535);}
    int roof(){return ceiling;}
    int maxY(){return 320;}
    int minY(){return -64;}
    int topY(){return snapshot.maxY+1;}
    ChunkSnapshot chunk(int x,int z){return snapshot;}
    boolean isSeen(int x,int y,int z){return true;}
}
class VoxelReader {
    final ChunkSource s;
    VoxelReader(ChunkSource source){s=source;}
    static final int UNKNOWN=-1;
    static final boolean DEBUG=false;
    final List<Long> missing=List.of();
    int state(int x,int y,int z){return s.voxels.getOrDefault(s.key(x,y,z),y<=58?1:0);}
    ChunkSnapshot snapshot(int x,int z){return s.snapshot;}
    int skyLight(int x,int y,int z){return 0;}
    int blockLight(int x,int y,int z){return 0;}
}
class BlockLooks {
    static final byte AIR=0,SOLID=1,WATER=2,LAVA=3,GLASS=4,PLANT=5;
    static final byte TINT_NONE=0,TINT_GRASS=1,TINT_FOLIAGE=2,TINT_DRY_FOLIAGE=3,TINT_WATER=4;
    final byte[] kind=new byte[512],tint=new byte[512];
    final boolean[] spawnOn=new boolean[512],spawnIn=new boolean[512];
    final int[] top=new int[512],side=new int[512],topTinted=new int[512],sideTinted=new int[512],
        constantTint=new int[512],emission=new int[512];
    final float[] topTintWeight=new float[512],sideTintWeight=new float[512];
}
class BiomeTints {static ChunkSnapshot.Tints of(ChunkSnapshot c){throw new AssertionError();}}
class Overlays {
    static final int CHUNK_WEST=1,CHUNK_NORTH=2,SLIME=4,SPAWN_ANY_TIME=8,SPAWN_AT_NIGHT=16,DAYLIGHT_SPAWN_LIMIT=7;
    Long slimeSeed(){return null;}
    static boolean slimeChunk(long n,int x,int z){return false;}
    boolean spawnSpots(){return false;}
}
