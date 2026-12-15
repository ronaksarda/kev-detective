CC ?= qcc
V ?= gcc_ntoaarch64le
CFLAGS ?= -Wall -Wextra -O2

TARGET := repro_inversion
SRCS := repro_inversion.c

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(SRCS)
	$(CC) -V$(V) $(CFLAGS) -o $(TARGET) $(SRCS)

clean:
	rm -f $(TARGET) *.o
