//! The engine and the host talk in frames on the host's standard input and output: a little-endian u32 length and a
//! JSON header, then a u32 length and a payload of raw bytes (interleaved f32 samples for `process`, else empty).

use std::io::{self, Read, Write};

use serde_json::Value;

pub struct Message {
    pub header: Value,
    pub payload: Vec<u8>,
}

fn read_chunk(input: &mut impl Read) -> io::Result<Vec<u8>> {
    let mut size = [0u8; 4];
    input.read_exact(&mut size)?;
    let size = u32::from_le_bytes(size) as usize;
    if size > 1 << 30 {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "frame too large"));
    }
    let mut data = vec![0u8; size];
    input.read_exact(&mut data)?;
    Ok(data)
}

pub fn read(input: &mut impl Read) -> io::Result<Message> {
    let header = read_chunk(input)?;
    let payload = read_chunk(input)?;
    let header = serde_json::from_slice(&header).map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))?;
    Ok(Message { header, payload })
}

pub fn write(output: &mut impl Write, header: &Value, payload: &[u8]) -> io::Result<()> {
    let header = serde_json::to_vec(header).map_err(io::Error::other)?;
    output.write_all(&(header.len() as u32).to_le_bytes())?;
    output.write_all(&header)?;
    output.write_all(&(payload.len() as u32).to_le_bytes())?;
    output.write_all(payload)?;
    output.flush()
}

pub fn floats(bytes: &[u8]) -> Vec<f32> {
    bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect()
}

pub fn bytes(samples: &[f32]) -> Vec<u8> {
    samples.iter().flat_map(|s| s.to_le_bytes()).collect()
}
