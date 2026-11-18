/**
 * Anchor 合约单元测试。
 * 
 * 验证 Anchor.sol 的核心逻辑：
 * - anchor() 成功写入哈希、记录区块高度并触发 Anchored 事件；
 * - exists() 正确返回是否存在（防止重复锚定）；
 * - metadataOf() 能够准确读取对应的 metadata；
 * - 重复锚定同一哈希必须回滚并抛出 "Already anchored"。
 * 
 * 运行：
 *     bun hardhat test test/Anchor.ts
 */

import { expect } from "chai";
import { network } from "hardhat";

const { ethers } = await network.create();

describe("Anchor Contract", function () {
  const testHash = "0x1111111111111111111111111111111111111111111111111111111111111111";
  const metadata = "MA-cross_BTC-USD_2024";

  it("Should anchor a hash and emit the Anchored event", async function () {
    const anchor = await ethers.deployContract("Anchor");

    const currentBlock = await ethers.provider.getBlockNumber();
    
    await expect(anchor.anchor(testHash, metadata))
      .to.emit(anchor, "Anchored")
      .withArgs(testHash, BigInt(currentBlock) + 1n, metadata);
  });

  it("Should correctly track existence and prevent duplicate anchoring", async function () {
    const anchor = await ethers.deployContract("Anchor");

    let exists = await anchor.exists(testHash);
    expect(exists).to.be.false;

    await anchor.anchor(testHash, metadata);

    exists = await anchor.exists(testHash);
    expect(exists).to.be.true;

    await expect(anchor.anchor(testHash, "another metadata")).to.be.rejectedWith(
      "Already anchored"
    );
  });

  it("Should return the correct metadata after anchoring", async function () {
    const anchor = await ethers.deployContract("Anchor");
    await anchor.anchor(testHash, metadata);

    const storedMetadata = await anchor.metadataOf(testHash);
    expect(storedMetadata).to.equal(metadata);
  });
});
