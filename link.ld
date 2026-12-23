ENTRY(Reset_Handler)
SECTIONS {
  . = 0x08000000;
  .isr_vector : { KEEP(*(.isr_vector)) }
  .text : { *(.text*) *(.rodata*) }
}
