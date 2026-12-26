https://github.com/sahlberg/fuse-nfs/tree/6889a5b5a552521a0ba0b955950b635924ba3c29
cc -O2 -D_FORTIFY_SOURCE=2 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now -pthread -I/usr/include/fuse fuse/fuse-nfs.c -lfuse -lnfs -o fuse-nfs
